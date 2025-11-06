# Stream Forge


A high-performance Python tool for downloading and processing media content from CDN services. Supports HLS streams, MP4 files, and JPEG sequences with optimized parallel downloading.

## ⚠️ Disclaimer

This tool is provided **for educational and research purposes only**. Users are solely responsible for ensuring their use complies with:

- All applicable local, state, national, and international laws
- The terms of service of any websites or services accessed
- Copyright and intellectual property rights
- Privacy rights and regulations

**The authors and contributors:**
- Do NOT endorse or encourage any illegal activity
- Do NOT take responsibility for how this tool is used
- Do NOT provide support for circumventing access controls or DRM
- Do NOT guarantee the tool's functionality or fitness for any purpose

**By using this software, you agree that:**
- You will only access content you have legal rights to download
- You will comply with all applicable laws and regulations
- You assume all risks and responsibilities for your actions
- The authors are not liable for any damages or legal consequences

## Features

- 🚀 **High-Performance Parallel Downloads** - Up to 10x faster than sequential downloads
- 📺 **Multiple Format Support** - HLS (.m3u8), MP4, and JPEG sequences
- 🔄 **Automatic Retry Logic** - Handles transient failures gracefully
- 💾 **Custom Temp Directory** - Save to any drive to avoid space issues
- 🎯 **Smart Detection** - Automatically detects content type and domain
- 🌐 **Domain Agnostic** - Works with any CDN, auto-detects headers from URL
- 📊 **Progress Tracking** - Real-time download progress
- 🧹 **Auto Cleanup** - Automatically removes temp files after completion
- 🔧 **Configurable** - Adjust concurrency, timeouts, and more

## Requirements

- Python 3.10+
- ffmpeg (must be in PATH)
- Required Python packages:
  - requests
  - opencv-python (cv2)
  - numpy

## Installation

```bash
# Clone the repository
git clone https://github.com/yourusername/stream-forge.git
cd stream-forge

# Install dependencies
pip install -r requirements.txt

# Ensure ffmpeg is installed
# Windows: winget install ffmpeg
# Linux: sudo apt install ffmpeg
# macOS: brew install ffmpeg
```

## Getting the URL

1. Open browser DevTools (F12)
2. Go to **Network** tab
3. Select your desired video quality
4. Play the video
5. Look for requests like `video*.jpeg` or `*.ts` files
6. Copy the full URL (e.g., `https://cdn.com/uuid/720p/video145.jpeg`)

![Network Tab Example](https://via.placeholder.com/800x200.png?text=Look+for+video*.jpeg+in+Network+tab)

## Usage

```bash
# Basic usage - paste the URL you copied
python stream_forge.py --url "https://cdn-domain.com/uuid/720p/video1.jpeg"

# With custom temp directory (recommended)
python stream_forge.py --url "YOUR_COPIED_URL" --temp-dir "E:\temp"
```

### Advanced Options

```bash
# Custom output name
python stream_forge.py --url <URL> --out "my_video.mp4"

# Adjust workers for your connection speed
python stream_forge.py --url <URL> --m3u8-workers 64  # Fast
python stream_forge.py --url <URL> --m3u8-workers 16  # Slow

# Debug mode
python stream_forge.py --url <URL> --debug
```

## Key Options

| Option | Default | Description |
|--------|---------|-------------|
| `--url` | Required | CDN URL from Network tab |
| `--temp-dir` | System temp | Custom temp directory (e.g., `E:\temp`) |
| `--out` | `{uuid}.mp4` | Output filename |
| `--m3u8-workers` | 32 | Concurrent downloads (16-64) |
| `--debug` | Off | Show detailed progress |

For all options: `python stream_forge.py --help`

## Performance

45-minute video (~690 segments): **~2-3 minutes** vs 9-12 min sequential

- Fast connection (64 workers): ~1-2 min
- Slow connection (16 workers): ~3-5 min

## Troubleshooting

| Issue | Solution |
|-------|----------|
| "Could not identify stream type" | Check URL format, run with `--debug` |
| "Too many failed segments" | Reduce workers: `--m3u8-workers 16` |
| "No space left" | Use `--temp-dir "E:\temp"` |
| "ffmpeg not found" | Install: `winget install ffmpeg` |

## License

MIT License - See [LICENSE](LICENSE) file for details.

This software is provided as-is, without any warranty. Use at your own risk.

## Contributing

Contributions are welcome! Please:

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests if applicable
5. Submit a pull request

## Support

Issues: [GitHub Issues](https://github.com/yourusername/stream-forge/issues)

Include `--debug` output when reporting bugs.

---

**License:** MIT | Educational purposes only. Respect copyright laws.

