#!/bin/bash
# RPi Monitor - Script de instalação (com Nginx reverse proxy)
set -e

echo "📦 A instalar dependências Python..."
pip3 install flask psutil --break-system-packages

echo "📁 A copiar ficheiros da app..."
mkdir -p /opt/rpi-monitor
cp app.py /opt/rpi-monitor/

echo "⚙️  A instalar serviço systemd..."
cp rpi-monitor.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable rpi-monitor
systemctl restart rpi-monitor

echo "🌐 A configurar Nginx..."
# Desativa o site default do nginx se existir
if [ -f /etc/nginx/sites-enabled/default ]; then
    rm /etc/nginx/sites-enabled/default
    echo "   → site 'default' do nginx desativado"
fi

cp nginx-rpi-monitor.conf /etc/nginx/sites-available/rpi-monitor

# Ativa o novo site
ln -sf /etc/nginx/sites-available/rpi-monitor /etc/nginx/sites-enabled/rpi-monitor

# Testa a configuração
echo "   → A testar configuração do Nginx..."
nginx -t

# Recarrega o nginx
systemctl reload nginx
echo "   → Nginx recarregado"

echo ""
echo "✅ RPi Monitor instalado com sucesso!"
echo "   Acede em: http://$(hostname -I | awk '{print $1}')"
echo ""
echo "   Arquitetura:"
echo "   Browser → Nginx :80 → Flask :8080 (127.0.0.1)"
echo ""
echo "   Comandos úteis:"
echo "   systemctl status rpi-monitor      # estado da app"
echo "   systemctl status nginx            # estado do nginx"
echo "   journalctl -u rpi-monitor -f      # logs da app"
echo "   nginx -t                          # testar config nginx"
echo ""
echo "   Para adicionar outra app no futuro:"
echo "   → Edita /etc/nginx/sites-available/rpi-monitor"
echo "   → Descomenta o bloco 'location /nome-app/'"
echo "   → Ajusta a porta e faz: systemctl reload nginx"
