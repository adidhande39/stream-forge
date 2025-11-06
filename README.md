# Surrit Media Downloader

A high-performance Python tool for downloading and processing media content from surrit.com CDN. Supports HLS streams, MP4 files, and JPEG sequences with optimized parallel downloading.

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
- 🎯 **Smart Detection** - Automatically detects content type
- 📊 **Progress Tracking** - Real-time download progress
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
git clone https://github.com/yourusername/surrit-downloader.git
cd surrit-downloader

# Install dependencies
pip install -r requirements.txt

# Ensure ffmpeg is installed
# Windows: winget install ffmpeg
# Linux: sudo apt install ffmpeg
# macOS: brew install ffmpeg
```

## Usage

### Simple Usage (Recommended)

```bash
# Just paste any surrit.com URL
python surrit_downloader.py --url "https://surrit.com/<UUID>/<SIZE>/video1.jpeg"

# Specify temp directory (recommended if C: drive is low on space)
python surrit_downloader.py --url "https://surrit.com/<UUID>/<SIZE>/video1.jpeg" --temp-dir "E:\temp"
```

### Advanced Usage

```bash
# Specify UUID and size separately
python surrit_downloader.py --uuid <UUID> --size 720p --temp-dir "E:\temp"

# Custom output filename
python surrit_downloader.py --url <URL> --out "my_video.mp4"

# Adjust concurrency for faster/slower connections
python surrit_downloader.py --url <URL> --m3u8-workers 64  # Fast connection
python surrit_downloader.py --url <URL> --m3u8-workers 16  # Slow connection

# Enable debug mode
python surrit_downloader.py --url <URL> --debug
```

## Command-Line Options

| Option | Default | Description |
|--------|---------|-------------|
| `--url` | - | Full surrit.com URL (easiest method) |
| `--uuid` | - | Content UUID |
| `--size` | 720p | Resolution (720p, 1080p, 1280x720, etc.) |
| `--out` | `{uuid}.mp4` | Output filename |
| `--temp-dir` | System temp | Custom temp directory |
| `--m3u8-workers` | 32 | Concurrent downloads for HLS |
| `--concurrency` | 32 | Concurrent downloads for JPEG mode |
| `--m3u8-parallel` | 1 | Enable parallel HLS (1=on, 0=off) |
| `--debug` | False | Enable debug output |

## Performance

For a typical 45-minute video (~690 segments):

| Method | Time | Notes |
|--------|------|-------|
| Sequential (ffmpeg) | ~9-12 min | Default ffmpeg behavior |
| **Parallel (this tool)** | **~2-3 min** | 32 workers, optimized |
| Parallel (high speed) | ~1-2 min | 64 workers, fast connection |

## Technical Details

### Optimizations

- **Parallel segment downloads** - Downloads multiple segments simultaneously
- **Connection pooling** - Reuses HTTP connections for efficiency
- **Automatic retry logic** - Retries failed downloads with exponential backoff
- **Smart rate limiting** - Reduces concurrency on retry to avoid server limits
- **Disabled streaming** - Reduces overhead for small files
- **Single thread pool** - Better resource utilization

### Architecture

```
┌─────────────────┐
│   Parse URL     │
└────────┬────────┘
         │
    ┌────▼─────┐
    │  Detect  │
    │  Format  │
    └────┬─────┘
         │
    ┌────▼──────────────┐
    │                   │
┌───▼────┐      ┌──────▼──────┐
│  HLS   │      │    MP4      │
│ (.m3u8)│      │  (direct)   │
└───┬────┘      └──────┬──────┘
    │                  │
┌───▼──────────────────▼───┐
│  Parallel Download with  │
│  ThreadPoolExecutor      │
└──────────┬───────────────┘
           │
      ┌────▼─────┐
      │  ffmpeg  │
      │  concat  │
      └────┬─────┘
           │
      ┌────▼─────┐
      │  Output  │
      │   .mp4   │
      └──────────┘
```

## Troubleshooting

### "Could not identify stream type"
- Check the URL is correct
- Try different sizes: `--size 1080p` or `--size 720p`
- Run with `--debug` to see what's being tested

### "Too many failed segments"
- Reduce concurrency: `--m3u8-workers 16`
- Check your internet connection
- Try again later (server may be rate limiting)

### "No space left on device"
- Use custom temp directory: `--temp-dir "E:\temp"`
- Ensure the temp drive has enough space

### "ffmpeg not found"
- Install ffmpeg and add it to PATH
- Verify with: `ffmpeg -version`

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

## Legal Notice

This tool is designed for legitimate use cases such as:
- Archiving personal content
- Research and educational purposes
- Testing CDN performance
- Network analysis

Users must ensure they have proper authorization to download any content. Unauthorized downloading of copyrighted material is illegal in most jurisdictions.

## Support

For issues and questions:
- Check the [Issues](https://github.com/yourusername/surrit-downloader/issues) page
- Read the documentation thoroughly
- Include debug output when reporting bugs

## Changelog

### v1.0.0 (2024)
- Initial release
- HLS parallel download support
- MP4 direct copy support
- JPEG sequence stitching
- URL parsing
- Automatic retry logic
- Custom temp directory support
- Progress tracking

## Acknowledgments

- Built with Python and ffmpeg
- Uses requests library for HTTP operations
- OpenCV for image processing (JPEG mode)

---

**Remember:** Always respect copyright laws and terms of service. This tool is for educational purposes only.

