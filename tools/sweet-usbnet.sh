#!/bin/sh
# Host side of the phone's USB Ethernet (kernel sweetusb=2, patches 0075-0077).
#   tools/sweet-usbnet.sh [LOGFILE] [READ_ONLY_IMAGE]
# Waits for the phone's CDC-ECM interface (host MAC 02:00:5e:77:ee:01),
# gives it 192.168.7.1/24 (the phone is 192.168.7.2), then prints the live
# kernel console the phone streams to UDP port 5140 (and appends it to
# LOGFILE if given). If READ_ONLY_IMAGE is given, also serves it on UDP/7777.
# Needs sudo for the interface address and Python 3 for the optional image server.
set -eu
mac=02:00:5e:77:ee:01
echo "waiting for the phone's USB Ethernet ($mac)..." >&2
until ip -o link | grep -qi "$mac"; do sleep 1; done
ifname=$(ip -o link | grep -i "$mac" | awk -F': ' '{print $2}' | cut -d@ -f1)
nmcli dev set "$ifname" managed no 2>/dev/null || true
sudo ip addr replace 192.168.7.1/24 dev "$ifname"
sudo ip link set "$ifname" up
echo "$ifname up: 192.168.7.1 <-> phone 192.168.7.2; live log on udp/5140" >&2
server_pid=
if [ $# -ge 2 ] && [ -n "$2" ]; then
	script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
	python3 "$script_dir/umi_udp_block_server.py" "$2" --bind 192.168.7.1 --peer 192.168.7.2 &
	server_pid=$!
	echo "read-only image server on udp/7777: $2 (pid $server_pid)" >&2
	trap 'kill "$server_pid" 2>/dev/null || true' EXIT INT TERM
fi
if [ $# -ge 1 ] && [ -n "$1" ]; then
	nc -ukl 5140 | tee -a "$1"
else
	nc -ukl 5140
fi
