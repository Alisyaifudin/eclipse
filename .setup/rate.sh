#!/bin/bash
cd /home/alisyaifudin/dev/js/eclipse
s1=$(stat -c%s data/ephem/de441.bsp)
sleep 8
s2=$(stat -c%s data/ephem/de441.bsp)
rate=$(( (s2 - s1) / 8 / 1024 ))
echo "download rate: ${rate} KB/s"
remaining=$(( (3307878400 - s2) / 1024 ))
if [ "$rate" -gt 0 ]; then
  mins=$(( remaining / rate / 60 ))
  echo "remaining: ~${mins} min"
fi
echo "now at: $(( s2 / 1048576 )) MB"
