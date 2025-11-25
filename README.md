# Medical Bot Setup

## Status
The bot is installed in `~/med_bot`.
It runs using a local Miniconda environment (Python 3.9) to support modern libraries.

## Managing the Bot
- **Start:** `./start.sh` (inside `~/med_bot`)
- **Stop:** `pkill -f "python bot.py"`
- **View Logs:** `tail -f bot.log`

## Important Warnings
1. **Conflict Error:** The logs show `Conflict: terminated by other getUpdates request`. This means another bot instance is running with the same token (maybe on your local machine?). **You must stop the other instance** for this one to work.
2. **Missing System Dependencies:**
   - `ffmpeg` (for voice messages)
   - `tesseract-ocr` (for image text recognition)
   - `antiword` (for .doc files)
   
   These could not be installed due to lack of `sudo` (root) permissions. 
   The bot will work for text and PDF/DOCX, but images and voice messages may fail.
   
   **To fix (if you have sudo):**
   ```bash
   sudo apt-get update
   sudo apt-get install -y ffmpeg antiword tesseract-ocr libtesseract-dev poppler-utils
   ```
   
   **To fix via Conda (partial fix):**
   ```bash
   ~/miniconda/bin/conda install -c conda-forge ffmpeg tesseract
   ```


