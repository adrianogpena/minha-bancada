#!/usr/bin/env bash
# Equivalente ao infra/proxy_br/cloud-init.yaml, aplicado por SSH (o console da Magalu não tem campo user-data).
set -e
export DEBIAN_FRONTEND=noninteractive
sudo apt-get update -qq
sudo apt-get install -y -qq unattended-upgrades fail2ban >/dev/null
sudo useradd -m -s /usr/sbin/nologin tunel 2>/dev/null || true
sudo passwd -l tunel >/dev/null
sudo install -d -m 700 -o tunel -g tunel /home/tunel/.ssh
echo 'restrict,port-forwarding ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGftfqCnOLIjQksV8NKzTKKDTD9wUKCWKT3EtMDRJctu' | sudo tee /home/tunel/.ssh/authorized_keys >/dev/null
sudo chown tunel:tunel /home/tunel/.ssh/authorized_keys
sudo chmod 600 /home/tunel/.ssh/authorized_keys
sudo tee /etc/ssh/sshd_config.d/10-proxy-br.conf >/dev/null <<'EOF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
Match User tunel
  AllowTcpForwarding local
  GatewayPorts no
  PermitTunnel no
  PermitTTY no
  X11Forwarding no
  AllowAgentForwarding no
  ForceCommand /bin/false
EOF
sudo sshd -t
sudo systemctl enable --now fail2ban
sudo systemctl restart ssh
echo "== verificação =="
getent passwd tunel
sudo cat /etc/ssh/sshd_config.d/10-proxy-br.conf | head -3
systemctl is-active fail2ban ssh
systemctl is-enabled unattended-upgrades
dpkg -l unattended-upgrades fail2ban | awk '/^ii/{print $2,$3}'
