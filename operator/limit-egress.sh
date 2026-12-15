#!/usr/bin/env bash
# Guest startup only. No peering or Docker startup until the single IPv4 interface is capped.
set -euo pipefail
[[ $EUID = 0 ]]
install -d /etc/systemd/system/docker.service.d
cat >/usr/local/sbin/limit-lab-net <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
mapfile -t nets < <(ip -4 -o route show default | awk '{for(i=1;i<=NF;i++)if($i=="dev")print $(i+1)}' | sort -u)
[[ ${#nets[@]} == 1 && ${nets[0]} =~ ^[a-zA-Z0-9_-]+$ ]]
dev=${nets[0]}
tc qdisc replace dev "$dev" root tbf rate 800kbit burst 64kb latency 600ms
tc -s qdisc show dev "$dev" | grep -iE 'qdisc tbf .*root.*rate 800[Kk]bit'
EOF
chmod 0755 /usr/local/sbin/limit-lab-net
cat >/etc/systemd/system/lab-egress.service <<'EOF'
[Unit]
Description=Calibration lab egress ceiling
After=network-online.target
Wants=network-online.target
Before=docker.service
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/limit-lab-net
RemainAfterExit=yes
[Install]
WantedBy=multi-user.target
EOF
cat >/etc/systemd/system/docker.service.d/lab.conf <<'EOF'
[Unit]
Requires=lab-egress.service
After=lab-egress.service
[Service]
ExecStartPre=/usr/local/sbin/limit-lab-net
EOF
systemctl daemon-reload
systemctl enable --now lab-egress.service
systemctl is-active --quiet lab-egress.service
echo 'PDP lab egress cap active'
