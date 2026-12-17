#!/usr/bin/env bash
#
# ./setup.sh
#
#
#
chmod +x *.sh

pip install -r requirements.txt

sudo ./allow-ports.sh
