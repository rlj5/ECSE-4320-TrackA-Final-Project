#!/usr/bin/env bash
set -euo pipefail

if ! command -v apt-get >/dev/null; then
    echo 'This setup script targets Ubuntu/Debian. Install GCC, Python 3, Pillow, Matplotlib and util-linux on your distribution.' >&2
    exit 1
fi
sudo apt-get update
sudo apt-get install build-essential python3 python3-pil python3-matplotlib python3-numpy util-linux git

