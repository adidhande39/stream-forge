#!/usr/bin/env python3
"""
Stream Forge - High-performance CDN media processor
- Detects whether content is JPEG sequence, HLS (.m3u8), or MP4
- If HLS/MP4: uses ffmpeg -c copy (fastest, no re-encode)
- If JPEGs: downloads frames in parallel, stitches via OpenCV

Features:
- Auto-detects domain/headers from URL
- Parallel segment downloads for 5-10x speed improvement
- Automatic retry logic for failed segments
- Custom temp directory support
- Works with any CDN following standard URL patterns
"""

import argparse
import os
import time
import tempfile
import subprocess
import sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from requests.adapters import HTTPAdapter, Retry
import cv2
import numpy as np
from urllib.parse import urljoin, urlparse

def get_default_headers(origin_url: str = None, referer_url: str = None):
    """Build headers with optional custom origin/referer"""
    return {
        "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/141.0.0.0 Safari/537.36"),
        "Origin": origin_url if origin_url else "",
        "Referer": referer_url if referer_url else "",
        "Accept": "*/*",
        "Accept-Language": "en-US,en;q=0.9",
    }

# ------------------- utils -------------------

def make_session(connect_timeout: float, read_timeout: float, pool: int, cookie: str | None, 
                 origin_url: str = None, referer_url: str = None) -> requests.Session:
    s = requests.Session()
    headers = get_default_headers(origin_url, referer_url)
    # Remove empty headers
    s.headers.update({k: v for k, v in headers.items() if v})
    if cookie:
        s.headers["Cookie"] = cookie
    retries = Retry(
        total=3, backoff_factor=0.25,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=["GET"],
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retries, pool_connections=pool, pool_maxsize=pool)
    s.mount("http://", adapter)
    s.mount("https://", adapter)
    s.request_timeout = (connect_timeout, read_timeout)  # type: ignore[attr-defined]
    return s

def sniff_kind(session: requests.Session, url: str, debug: bool) -> str:
    """Return 'jpeg','m3u8','mp4','unknown'"""
    try:
        # Disable streaming - we only need first 512 bytes anyway
        r = session.get(url, timeout=getattr(session, "request_timeout", (6, 8)), stream=False)
        ct = (r.headers.get("Content-Type") or "").lower()
        head = r.content[:512]
        if r.status_code == 200:
            if b"#EXTM3U" in head or "mpegurl" in ct:
                return "m3u8"
            if head[:4] == b"\x00\x00\x00\x18" and b"ftyp" in head[:32]:
                return "mp4"
            if head[:2] == b"\xff\xd8" and head[-2:] == b"\xff\xd9":
                return "jpeg"
            if b"ftyp" in head:
                return "mp4"
        return "unknown"
    except Exception as e:
        if debug:
            print(f"[sniff] failed: {url} -> {e}")
        return "unknown"

def ffmpeg_headers(cookie: str | None, origin_url: str = None, referer_url: str = None) -> str:
    hdr = "User-Agent: Mozilla/5.0\r\n"
    if origin_url:
        hdr += f"Origin: {origin_url}\r\n"
    if referer_url:
        hdr += f"Referer: {referer_url}\r\n"
    if cookie:
        hdr += f"Cookie: {cookie}\r\n"
    return hdr

def run_ffmpeg_handover(src_url: str, out_path: Path, cookie: str | None, debug: bool, ffmpeg_fast: bool,
                        origin_url: str = None, referer_url: str = None):
    # Build args
    cmd = ["ffmpeg", "-y", "-headers", ffmpeg_headers(cookie, origin_url, referer_url)]
    if ffmpeg_fast:
        # Keep-alive + resilient reconnects (helps speed on flaky CDNs)
        cmd += [
            "-http_persistent", "1",
            "-reconnect", "1",
            "-reconnect_streamed", "1",
            "-reconnect_on_network_error", "1",
            "-reconnect_on_http_error", "4xx,5xx",
            "-rw_timeout", "15000000",  # 15s microseconds
        ]
    cmd += ["-i", src_url, "-c", "copy", str(out_path)]
    if debug:
        print("[ffmpeg]", " ".join(cmd))
    # Let ffmpeg output live to terminal
    proc = subprocess.run(cmd)
    if proc.returncode != 0:
        raise RuntimeError("ffmpeg direct copy failed")

# ------------- HLS: parallel segment mode (optional) -------------

def fetch_text(session: requests.Session, url: str, timeout=(6, 10)) -> str:
    r = session.get(url, timeout=timeout)
    r.raise_for_status()
    return r.text

def choose_variant_from_master(master_text: str, master_url: str, prefer_res=True) -> str | None:
    lines = [ln.strip() for ln in master_text.splitlines() if ln.strip()]
    variants = []
    last_inf = None
    for ln in lines:
        if ln.startswith("#EXT-X-STREAM-INF"):
            last_inf = ln
        elif not ln.startswith("#"):
            if last_inf is not None:
                # parse bandwidth / resolution
                bw = None; res = None
                parts = last_inf.split(":")[1].split(",")
                for p in parts:
                    if "BANDWIDTH=" in p:
                        try: bw = int(p.split("=",1)[1])
                        except: pass
                    if "RESOLUTION=" in p:
                        try:
                            rs = p.split("=",1)[1]
                            w,h = rs.split("x")
                            res = (int(w), int(h))
                        except: pass
                variants.append((bw, res, urljoin(master_url, ln)))
                last_inf = None
    if not variants:
        return None
    # pick by resolution then bandwidth as tie-breaker
    if prefer_res:
        variants.sort(key=lambda x: ((x[1][0]*x[1][1]) if x[1] else 0, x[0] or 0), reverse=True)
    else:
        variants.sort(key=lambda x: (x[0] or 0), reverse=True)
    return variants[0][2]

def parse_media_playlist(text: str, base_url: str):
    """Returns (segments[list of abs urls], encrypted:bool)"""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    segs = []
    encrypted = any(ln.startswith("#EXT-X-KEY") for ln in lines)
    for i, ln in enumerate(lines):
        if ln.startswith("#EXTINF"):
            # next non-comment line is the segment URI
            j = i + 1
            while j < len(lines) and lines[j].startswith("#"):
                j += 1
            if j < len(lines):
                seg_url = lines[j]
                # Handle both absolute and relative URLs
                segs.append(urljoin(base_url, seg_url))
    return segs, encrypted

def download_one(session: requests.Session, url: str, dest: Path, retries=3) -> bool:
    for attempt in range(retries+1):
        try:
            # Disable streaming for TS segments - reduces overhead for small files
            # Increase timeout for slower connections
            r = session.get(url, timeout=(10, 20), stream=False)
            if r.status_code == 200:
                dest.write_bytes(r.content)
                return True
            elif r.status_code == 429:  # Rate limited
                time.sleep(1.0 * (attempt + 1))
                continue
        except Exception as e:
            if attempt == retries:
                # Last attempt failed, log it
                pass
        # Exponential backoff with jitter
        if attempt < retries:
            import random
            delay = 0.1 * (2 ** attempt) + random.uniform(0, 0.1)
            time.sleep(delay)
    return False

def hls_parallel_download(session: requests.Session, m3u8_url: str, out_path: Path,
                          concurrency: int, debug: bool, temp_dir: str | None = None) -> bool:
    # Fetch master/media and resolve best media playlist
    master_text = fetch_text(session, m3u8_url)
    if "#EXT-X-STREAM-INF" in master_text:
        media_url = choose_variant_from_master(master_text, m3u8_url)
        if not media_url:
            if debug: print("[hls] no variants found in master")
            return False
        if debug: print(f"[hls] chosen variant: {media_url}")
        media_text = fetch_text(session, media_url)
        playlist_url = media_url
    else:
        media_text = master_text
        playlist_url = m3u8_url

    segs, encrypted = parse_media_playlist(media_text, playlist_url)
    if encrypted:
        if debug: print("[hls] playlist is encrypted (EXT-X-KEY). Falling back to ffmpeg.")
        return False
    if not segs:
        if debug: print("[hls] no segments found in media playlist")
        return False

    tmpdir = Path(tempfile.mkdtemp(prefix="stream_forge_hls_", dir=temp_dir))
    if debug: print(f"[hls] tmp: {tmpdir}")
    print(f"[i] Downloading {len(segs)} segments with {concurrency} workers...")
    
    # Download segments in parallel
    ok_count = 0
    completed = 0
    failed_segs = []
    
    with ThreadPoolExecutor(max_workers=concurrency) as ex:
        future_map = {}
        for idx, seg_url in enumerate(segs, 1):
            # Detect file extension from URL to preserve it (might be .jpeg, .ts, etc.)
            seg_ext = Path(urlparse(seg_url).path).suffix or ".ts"
            seg_path = tmpdir / f"seg_{idx:06d}{seg_ext}"
            future_map[ex.submit(download_one, session, seg_url, seg_path)] = (idx, seg_url, seg_path)
        
        for fut in as_completed(future_map):
            idx, seg_url, p = future_map[fut]
            ok = fut.result()
            completed += 1
            if ok:
                ok_count += 1
            else:
                failed_segs.append((idx, seg_url, p))
                if debug:
                    print(f"[hls] miss {idx}: {seg_url}")
            
            if completed % 100 == 0 or completed == len(segs):
                print(f"[i] Progress: {completed}/{len(segs)} segments ({ok_count} ok, {len(failed_segs)} failed)")
    
    # Retry failed segments with reduced concurrency to avoid rate limiting
    if failed_segs:
        print(f"[i] Retrying {len(failed_segs)} failed segments...")
        retry_ok = 0
        with ThreadPoolExecutor(max_workers=max(4, concurrency // 4)) as ex:
            retry_futures = {}
            for idx, seg_url, seg_path in failed_segs:
                retry_futures[ex.submit(download_one, session, seg_url, seg_path)] = (idx, seg_url)
            
            for fut in as_completed(retry_futures):
                idx, seg_url = retry_futures[fut]
                if fut.result():
                    retry_ok += 1
                    ok_count += 1
                elif debug:
                    print(f"[hls] retry miss {idx}: {seg_url}")
        
        print(f"[i] Recovered {retry_ok}/{len(failed_segs)} segments on retry")
    
    if ok_count != len(segs):
        if debug: print(f"[hls] downloaded {ok_count}/{len(segs)} segments. Falling back to ffmpeg.")
        # cleanup partial - handle all possible extensions
        try:
            for pattern in ["seg_*.ts", "seg_*.jpeg", "seg_*.jpg", "seg_*.mp4"]:
                for p in tmpdir.glob(pattern):
                    p.unlink(missing_ok=True)
        except: pass
        try: tmpdir.rmdir()
        except: pass
        return False

    # Write concat list - detect actual file extension
    list_path = tmpdir / "list.txt"
    with open(list_path, "w", encoding="utf-8") as f:
        for idx in range(1, len(segs)+1):
            # Try to find the actual file (might have different extensions)
            seg_file = None
            for ext in [".ts", ".jpeg", ".jpg", ".mp4"]:
                candidate = tmpdir / f"seg_{idx:06d}{ext}"
                if candidate.exists():
                    seg_file = candidate
                    break
            if seg_file and seg_file.exists():
                f.write(f"file '{seg_file.as_posix()}'\n")
            else:
                # Fallback to .ts
                f.write(f"file '{(tmpdir / f'seg_{idx:06d}.ts').as_posix()}'\n")

    # Concat copy
    cmd = [
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0",
        "-i", str(list_path),
        "-c", "copy",
        str(out_path),
    ]
    if debug:
        print("[ffmpeg-concat]", " ".join(cmd))
    proc = subprocess.run(cmd)
    
    # Cleanup temp - handle all possible extensions
    if debug:
        print(f"[i] Cleaning up temp directory: {tmpdir}")
    try:
        for pattern in ["seg_*.ts", "seg_*.jpeg", "seg_*.jpg", "seg_*.mp4"]:
            for p in tmpdir.glob(pattern):
                p.unlink(missing_ok=True)
        list_path.unlink(missing_ok=True)
        tmpdir.rmdir()
        if debug:
            print(f"[✓] Cleaned up temp directory")
    except Exception as e:
        if debug:
            print(f"[!] Failed to cleanup temp: {e}")
    
    return proc.returncode == 0

# ------------------- jpeg mode -------------------

def is_valid_jpeg_bytes(b: bytes) -> bool:
    return b and b[:2] == b"\xFF\xD8" and b[-2:] == b"\xFF\xD9"

def try_imdecode_as_bgr(data: bytes):
    arr = np.frombuffer(data, dtype=np.uint8)
    return cv2.imdecode(arr, cv2.IMREAD_COLOR)

def fetch_frame(url: str, session: requests.Session, debug=False, force_decode=False):
    try:
        # Disable streaming for small JPEG files - reduces overhead
        r = session.get(url, timeout=getattr(session,"request_timeout",(10,15)), stream=False)
        ctype = (r.headers.get("Content-Type") or "").lower()
        if r.status_code == 200 and "image/jpeg" in ctype:
            data = r.content
            if is_valid_jpeg_bytes(data):
                return data
            if force_decode:
                img = try_imdecode_as_bgr(data)
                if img is not None:
                    ok, enc = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY),95])
                    if ok:
                        return enc.tobytes()
            if debug:
                print(f"[err] invalid jpeg {url} len={len(data)}")
        else:
            if debug:
                print(f"[err] status={r.status_code} type={ctype} url={url}")
    except Exception as e:
        if debug:
            print(f"[exc] {url} -> {e}")
    return None

def run_jpeg_mode(base, prefix, start, fps, out_path, args, session):
    temp_dir = Path(tempfile.mkdtemp(prefix="stream_forge_frames_", dir=args.temp_dir))
    if args.debug:
        print(f"[i] Temp directory: {temp_dir}")
    idx, misses, saved_paths, got_any = start, 0, [], False
    # Use a single executor for all downloads - more efficient than creating one per batch
    ex = ThreadPoolExecutor(max_workers=args.concurrency)

    try:
        while True:
            # Submit batch of downloads
            batch_futures = {}
            for i in range(idx, idx + args.batch):
                url = f"{base}/{prefix}{i}.jpeg"
                fut = ex.submit(fetch_frame, url, session, args.debug, args.force_decode)
                batch_futures[fut] = (i, url)
            
            # Process completed downloads from this batch
            batch_any_success = False
            for fut in as_completed(batch_futures):
                i, url = batch_futures[fut]
                data = fut.result()
                if data is None:
                    if got_any: misses += 1
                    continue
                got_any = True
                misses = 0
                batch_any_success = True
                fp = temp_dir / f"frame_{i:06d}.jpg"
                fp.write_bytes(data)
                saved_paths.append(fp)
                if args.debug: print(f"[ok] {url} -> {fp.name}")
            
            # Check if we should stop
            if not got_any:
                if misses >= max(2, args.max_misses):
                    print("[!] Could not find any frames.")
                    break
                misses += 1
            else:
                if misses >= args.max_misses:
                    print(f"[i] Reached {misses} consecutive misses after {len(saved_paths)} frames. Stopping.")
                    break
            
            idx += args.batch
            if args.sleep > 0: time.sleep(args.sleep)
        
        ex.shutdown(wait=True)

        if not saved_paths:
            print("[!] No frames downloaded. Nothing to stitch.")
            # Cleanup empty temp dir
            try:
                temp_dir.rmdir()
            except:
                pass
            return

        print(f"[i] Stitching {len(saved_paths)} frames into {out_path} at {fps} fps")
        first = cv2.imdecode(np.fromfile(str(saved_paths[0]),dtype="uint8"), cv2.IMREAD_COLOR) if os.name=="nt" else cv2.imread(str(saved_paths[0]))
        if first is None: print("[!] Failed to read first frame."); return
        h,w=first.shape[:2]
        vw=cv2.VideoWriter(str(out_path), cv2.VideoWriter_fourcc(*"mp4v"), fps,(w,h))
        def read_img(p:Path):
            if os.name=="nt":
                try: return cv2.imdecode(np.fromfile(str(p),dtype="uint8"), cv2.IMREAD_COLOR)
                except: return cv2.imread(str(p))
            else: return cv2.imread(str(p))
        for i,p in enumerate(sorted(saved_paths),1):
            img=read_img(p)
            if img is None: continue
            if img.shape[1]!=w or img.shape[0]!=h: img=cv2.resize(img,(w,h))
            vw.write(img)
        vw.release()
        print(f"[✓] Done: {out_path.resolve()}")
        
        # Cleanup temp directory
        if args.debug:
            print(f"[i] Cleaning up temp directory: {temp_dir}")
        try:
            import shutil
            shutil.rmtree(temp_dir)
            if args.debug:
                print(f"[✓] Cleaned up temp directory")
        except Exception as e:
            print(f"[!] Warning: Could not cleanup temp directory {temp_dir}: {e}")
            print(f"[!] Please manually delete: {temp_dir}")
    except Exception as e:
        print(f"[!] Error during processing: {e}")
        print(f"[!] Temp files left at: {temp_dir}")
    finally:
        ex.shutdown(wait=True)

# ------------------- main -------------------

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--uuid"); ap.add_argument("--size",default="720p")
    ap.add_argument("--url", help="Full CDN URL (alternative to --uuid and --size)")
    ap.add_argument("--origin", help="Custom Origin header (optional, auto-detected from URL)")
    ap.add_argument("--referer", help="Custom Referer header (optional, auto-detected from URL)")
    ap.add_argument("--prefix",default="video"); ap.add_argument("--start",type=int,default=1)
    ap.add_argument("--fps",type=int,default=30); ap.add_argument("--out",default="output.mp4")
    ap.add_argument("--max-misses",type=int,default=3); ap.add_argument("--sleep",type=float,default=0.0)
    ap.add_argument("--concurrency",type=int,default=32, help="Concurrent downloads (increased default for speed)"); ap.add_argument("--batch",type=int,default=128, help="Frames per batch (increased for better pipelining)")
    ap.add_argument("--connect-timeout",type=float,default=6.0); ap.add_argument("--read-timeout",type=float,default=8.0)
    ap.add_argument("--debug",action="store_true"); ap.add_argument("--cookie",default=None)
    ap.add_argument("--force-decode",action="store_true")
    # HLS speed controls
    ap.add_argument("--ffmpeg-fast", type=int, default=1, help="Use keep-alive & reconnect flags with ffmpeg (1=on)")
    ap.add_argument("--m3u8-parallel", type=int, default=1, help="Parallel segment downloads (1=on by default for speed). Falls back if encrypted.")
    ap.add_argument("--m3u8-workers", type=int, default=32, help="Workers for --m3u8-parallel (balanced for speed and reliability)")
    ap.add_argument("--temp-dir", default=None, help="Custom temp directory (e.g., E:\\temp). Uses system default if not specified.")
    args=ap.parse_args()

    # Parse URL if provided
    if args.url:
        # Extract domain, UUID and size from URL like:
        # https://cdn-domain.com/39ba2fc8-96b8-494b-a486-d25cdf38f767/1280x720/video1.jpeg
        # https://example.com/88d4a816-d735-44a8-a045-3bd5d11778bf/720p/video5.jpeg
        import re
        from urllib.parse import urlparse
        
        parsed = urlparse(args.url)
        base_domain = f"{parsed.scheme}://{parsed.netloc}"
        
        # Extract UUID (hexadecimal with dashes) and size from path
        match = re.search(r'/([a-f0-9-]{36})/([^/]+)', args.url)
        if match:
            args.uuid = match.group(1)
            args.size = match.group(2)
            print(f"[i] Parsed from URL: Domain={base_domain}, UUID={args.uuid}, Size={args.size}")
            
            # Auto-detect origin and referer from URL if not provided
            if not args.origin:
                args.origin = base_domain
            if not args.referer:
                args.referer = base_domain + "/"
        else:
            print("[!] Could not parse UUID and size from URL")
            print("[!] Expected format: https://domain.com/<UUID>/<SIZE>/...")
            print("[!] UUID should be 36 characters with dashes (e.g., 39ba2fc8-96b8-494b-a486-d25cdf38f767)")
            return
    
    # Validate required arguments
    if not args.uuid:
        print("[!] Error: Either --url or --uuid is required")
        print("[!] Examples:")
        print("[!]   python stream_forge.py --url https://cdn-domain.com/39ba2fc8-96b8-494b-a486-d25cdf38f767/1280x720/video1.jpeg")
        print("[!]   python stream_forge.py --uuid 39ba2fc8-96b8-494b-a486-d25cdf38f767 --size 1280x720")
        return

    # Extract base domain from URL or construct from parsed info
    if args.url:
        parsed = urlparse(args.url)
        cdn_domain = f"{parsed.scheme}://{parsed.netloc}"
        base = f"{cdn_domain}/{args.uuid}/{args.size}"
    else:
        # If no URL provided, user must specify domain or we use a default
        print("[!] Warning: No URL provided. Please specify full URL with --url for best results.")
        print("[!] Or manually specify --origin and --referer if needed.")
        base = f"https://cdn-domain.com/{args.uuid}/{args.size}"  # Generic fallback
    # If output is default "output.mp4", use UUID as filename instead
    if args.out == "output.mp4":
        out_path = Path(f"{args.uuid}.mp4")
    else:
        out_path = Path(args.out)

    session=make_session(args.connect_timeout, args.read_timeout, pool=max(32,args.concurrency*2), 
                         cookie=args.cookie, origin_url=args.origin, referer_url=args.referer)

    # sniff
    candidates=[
        f"{base}/{args.prefix}{args.start}.jpeg",
        f"{base}/video.m3u8", f"{base}/index.m3u8", f"{base}/playlist.m3u8", f"{base}/master.m3u8",
        f"{base}/video.mp4", f"{base}/index.mp4", f"{base}/source.mp4",
    ]
    chosen,kind=None,"unknown"
    for u in candidates:
        k=sniff_kind(session,u,args.debug)
        if args.debug: print(f"[probe] {u} -> {k}")
        if k in("jpeg","m3u8","mp4"): chosen,kind=u,k; break

    if not chosen:
        print("[!] Could not identify stream type."); return

    if kind in ("m3u8", "mp4"):
        if kind == "m3u8" and args.m3u8_parallel > 0:
            if args.debug: print(f"[i] Trying parallel HLS download with {args.m3u8_workers} workers…")
            ok = hls_parallel_download(session, chosen, out_path, args.m3u8_workers, args.debug, args.temp_dir)
            if ok:
                print(f"[✓] Done -> {out_path}"); return
            else:
                if args.debug: print("[i] Parallel HLS failed or encrypted; falling back to ffmpeg.")
        print(f"[i] Detected {kind.upper()} stream. Using ffmpeg direct copy.")
        run_ffmpeg_handover(chosen, out_path, args.cookie, args.debug, bool(args.ffmpeg_fast),
                           args.origin, args.referer)
        print(f"[✓] Done -> {out_path}"); return

    if kind == "jpeg":
        run_jpeg_mode(base,args.prefix,args.start,args.fps,out_path,args,session)

if __name__=="__main__":
    main()


