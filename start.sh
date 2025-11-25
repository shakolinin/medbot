#!/bin/bash
# Ensure local bin is in PATH
export PATH=$HOME/.local/bin:/usr/bin:/bin:$PATH
cd "$(dirname "$0")" || exit 1

# Kill any existing bot processes
pkill -f "python3 bot.py" 2>/dev/null
sleep 2

# Start bot
echo "Starting bot..."
# Wait a bit for system to be ready after reboot
sleep 5
nohup /usr/bin/python3 bot.py >> bot.log 2>&1 &
sleep 3

# Check if started successfully
sleep 2
if pgrep -f "python3 bot.py" > /dev/null; then
    echo "Bot started successfully. PID: $(pgrep -f "python3 bot.py")"
    echo "--- Last 5 lines of bot.log ---"
    tail -n 5 bot.log 2>/dev/null || echo "Log file not found yet"
else
    echo "ERROR: Bot failed to start!"
    echo "--- Last 20 lines of bot.log ---"
    tail -n 20 bot.log 2>/dev/null || echo "Log file not found"
    exit 1
fi
