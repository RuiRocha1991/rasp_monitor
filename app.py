#!/usr/bin/env python3
import subprocess
import psutil
import os
import json
import time
import threading
from flask import Flask, jsonify, render_template_string, Response, request
from setproctitle import setproctitle
setproctitle('rpi-monitor')

app = Flask(__name__)

# SSE: último snapshot e lock para thread-safety
_last_snapshot = {}
_snapshot_lock = threading.Lock()

def collect_stats():
    """Recolhe todos os dados do sistema."""
    cpu_freq = psutil.cpu_freq()
    ram = psutil.virtual_memory()

    temp_cpu = None
    temp_gpu = None
    try:
        temps = psutil.sensors_temperatures()
        for key in ('cpu_thermal', 'coretemp', 'cpu-thermal', 'soc_thermal'):
            if key in temps and temps[key]:
                temp_cpu = temps[key][0].current
                break
    except Exception:
        pass
    try:
        result = subprocess.run(['vcgencmd', 'measure_temp'], capture_output=True, text=True, timeout=2)
        val = result.stdout.strip().replace("temp=", "").replace("'C", "")
        temp_gpu = float(val)
    except Exception:
        pass

    net = psutil.net_io_counters()
    try:
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
    except Exception:
        ip = None

    disks = []
    for part in psutil.disk_partitions(all=False):
        try:
            usage = psutil.disk_usage(part.mountpoint)
            disks.append({
                'mountpoint': part.mountpoint,
                'fstype': part.fstype,
                'used': usage.used,
                'total': usage.total,
                'percent': usage.percent,
            })
        except Exception:
            pass

    procs = []
    for p in psutil.process_iter(['pid', 'name', 'cpu_percent', 'memory_percent', 'memory_info']):
        try:
            mem_bytes = p.info['memory_info'].rss if p.info['memory_info'] else 0
            procs.append({
                'pid': p.info['pid'],
                'name': p.info['name'],
                'cpu': p.info['cpu_percent'] or 0,
                'mem': p.info['memory_percent'] or 0,
                'mem_bytes': mem_bytes,
            })
        except Exception:
            pass
    procs.sort(key=lambda x: x['cpu'], reverse=True)
    procs = procs[:50]

    return {
        'cpu': {
            'percent': psutil.cpu_percent(interval=None),
            'cores': psutil.cpu_count(logical=True),
            'freq': cpu_freq.current if cpu_freq else None,
        },
        'ram': {
            'percent': ram.percent,
            'used': ram.used,
            'total': ram.total,
        },
        'temp': {'cpu': temp_cpu, 'gpu': temp_gpu},
        'uptime': int(time.time() - psutil.boot_time()),
        'hostname': os.uname().nodename,
        'net': {
            'bytes_sent': net.bytes_sent,
            'bytes_recv': net.bytes_recv,
            'ip': ip,
        },
        'disks': disks,
        'processes': procs,
    }

def background_collector():
    """Thread que recolhe stats continuamente e deteta mudancas."""
    # Primeiro ciclo para inicializar cpu_percent
    psutil.cpu_percent(interval=None)
    time.sleep(1)
    while True:
        try:
            data = collect_stats()
            with _snapshot_lock:
                _last_snapshot.clear()
                _last_snapshot.update(data)
        except Exception:
            pass
        time.sleep(1)

# Inicia thread de recolha em background
collector_thread = threading.Thread(target=background_collector, daemon=True)
collector_thread.start()

HTML = '''<!DOCTYPE html>
<html lang="pt">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>RPi Monitor</title>
<style>
  @import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;700&family=Inter:wght@300;400;600&display=swap');

  :root {
    --bg:       #0d1117;
    --surface:  #161b22;
    --border:   #21262d;
    --accent:   #58a6ff;
    --green:    #3fb950;
    --yellow:   #d29922;
    --red:      #f85149;
    --muted:    #8b949e;
    --text:     #e6edf3;
  }

  * { box-sizing: border-box; margin: 0; padding: 0; }

  body {
    background: var(--bg);
    color: var(--text);
    font-family: 'Inter', sans-serif;
    min-height: 100vh;
    padding: 24px 16px;
  }

  header {
    display: flex;
    align-items: center;
    gap: 12px;
    margin-bottom: 32px;
  }

  .logo {
    width: 36px; height: 36px;
    background: linear-gradient(135deg, var(--accent), #a371f7);
    border-radius: 10px;
    display: grid; place-items: center;
    font-size: 18px;
  }

  h1 {
    font-size: 1.2rem;
    font-weight: 600;
    letter-spacing: .02em;
  }

  .subtitle { font-size: .8rem; color: var(--muted); margin-top: 2px; }

  .pulse {
    margin-left: auto;
    display: flex; align-items: center; gap: 6px;
    font-size: .75rem; color: var(--muted);
  }
  .pulse-dot {
    width: 7px; height: 7px; border-radius: 50%;
    background: var(--green);
    animation: pulse 2s ease-in-out infinite;
  }
  @keyframes pulse { 0%,100%{opacity:1} 50%{opacity:.3} }

  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
    gap: 16px;
    margin-bottom: 24px;
  }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 20px;
  }

  .card-label {
    font-size: .7rem;
    font-weight: 600;
    letter-spacing: .12em;
    text-transform: uppercase;
    color: var(--muted);
    margin-bottom: 12px;
    display: flex; align-items: center; gap: 6px;
  }

  .card-value {
    font-family: 'JetBrains Mono', monospace;
    font-size: 2.2rem;
    font-weight: 700;
    line-height: 1;
    margin-bottom: 10px;
  }

  .bar-wrap {
    background: var(--border);
    border-radius: 4px;
    height: 6px;
    overflow: hidden;
  }
  .bar {
    height: 100%;
    border-radius: 4px;
    transition: width .5s ease, background .5s ease;
  }

  .bar-meta {
    display: flex; justify-content: space-between;
    font-size: .72rem; color: var(--muted);
    margin-top: 6px;
  }

  /* temperature card */
  .temp-grid {
    display: flex; gap: 16px; flex-wrap: wrap;
  }
  .temp-item { flex: 1; min-width: 80px; }
  .temp-label { font-size: .65rem; color: var(--muted); margin-bottom: 4px; }
  .temp-val {
    font-family: 'JetBrains Mono', monospace;
    font-size: 1.4rem; font-weight: 700;
  }

  /* disk table */
  .disk-table { width: 100%; border-collapse: collapse; font-size: .8rem; }
  .disk-table th {
    text-align: left; color: var(--muted);
    font-size: .68rem; font-weight: 600;
    letter-spacing: .06em; text-transform: uppercase;
    padding-bottom: 8px;
  }
  .disk-table td { padding: 5px 0; vertical-align: middle; }
  .disk-table td:last-child { text-align: right; }
  .mini-bar-wrap { background: var(--border); border-radius: 3px; height: 4px; width: 80px; overflow: hidden; }
  .mini-bar { height: 100%; border-radius: 3px; transition: width .5s ease; }

  /* network */
  .net-row { display: flex; justify-content: space-between; margin-bottom: 8px; font-size: .82rem; }
  .net-label { color: var(--muted); }
  .net-val { font-family: 'JetBrains Mono', monospace; }

  /* actions */
  .actions-section { margin-top: 8px; }
  .actions-title {
    font-size: .7rem; font-weight: 600;
    letter-spacing: .12em; text-transform: uppercase;
    color: var(--muted); margin-bottom: 14px;
  }
  .actions-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
    gap: 10px;
  }

  .action-btn {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 14px 16px;
    cursor: pointer;
    text-align: left;
    transition: border-color .2s, background .2s;
    display: flex; align-items: flex-start; gap: 12px;
  }
  .action-btn:hover { border-color: var(--accent); background: #1c2230; }
  .action-btn:disabled { opacity: .45; cursor: not-allowed; }

  .action-icon { font-size: 1.3rem; flex-shrink: 0; margin-top: 1px; }
  .action-name { font-size: .85rem; font-weight: 600; margin-bottom: 3px; }
  .action-desc { font-size: .72rem; color: var(--muted); line-height: 1.4; }

  /* log */
  #log {
    margin-top: 16px;
    background: #0a0e13;
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 14px 16px;
    font-family: 'JetBrains Mono', monospace;
    font-size: .75rem;
    color: var(--green);
    min-height: 60px;
    max-height: 200px;
    overflow-y: auto;
    white-space: pre-wrap;
    display: none;
  }

  .color-ok     { color: var(--green); }
  .color-warn   { color: var(--yellow); }
  .color-danger { color: var(--red); }

  /* task manager */
  .tm-header {
    display: flex; align-items: center; justify-content: space-between;
    margin-bottom: 14px;
  }
  .tm-search {
    background: var(--bg);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 5px 10px;
    color: var(--text);
    font-size: .8rem;
    font-family: 'Inter', sans-serif;
    width: 180px;
    outline: none;
  }
  .tm-search:focus { border-color: var(--accent); }
  .tm-tabs {
    display: flex; gap: 6px; margin-bottom: 14px;
  }
  .tm-tab {
    background: none;
    border: 1px solid var(--border);
    border-radius: 6px;
    color: var(--muted);
    font-size: .72rem; font-weight: 600;
    padding: 4px 12px;
    cursor: pointer;
    transition: all .2s;
  }
  .tm-tab.active {
    background: var(--accent);
    border-color: var(--accent);
    color: #fff;
  }
  .proc-table { width: 100%; border-collapse: collapse; font-size: .78rem; }
  .proc-table th {
    text-align: left; color: var(--muted);
    font-size: .66rem; font-weight: 600;
    letter-spacing: .06em; text-transform: uppercase;
    padding-bottom: 8px; cursor: pointer; user-select: none;
  }
  .proc-table th:hover { color: var(--text); }
  .proc-table th.sorted { color: var(--accent); }
  .proc-table td { padding: 5px 4px; vertical-align: middle; border-top: 1px solid #1a1f26; }
  .proc-table tr:hover td { background: #1a1f26; }
  .ram-bar-cell { width: 80px; }
  .kill-btn {
    background: none;
    border: 1px solid var(--border);
    border-radius: 5px;
    color: var(--muted);
    font-size: .68rem;
    padding: 2px 7px;
    cursor: pointer;
    transition: all .15s;
    margin-left: 3px;
  }
  .kill-btn:hover { border-color: var(--yellow); color: var(--yellow); }
  .kill-btn.force:hover { border-color: var(--red); color: var(--red); }
  .kill-btn:disabled { opacity: .3; cursor: not-allowed; }
  .tm-notice {
    font-size: .72rem; color: var(--muted);
    margin-top: 10px; text-align: right;
  }

  footer {
    margin-top: 32px;
    text-align: center;
    font-size: .72rem;
    color: var(--muted);
  }
</style>
</head>
<body>

<header>
  <div class="logo">🍓</div>
  <div>
    <h1>RPi Monitor</h1>
    <div class="subtitle">Raspberry Pi — Sistema em tempo real</div>
  </div>
  <div class="pulse">
    <div class="pulse-dot"></div>
    <span id="last-update">–</span>
  </div>
</header>

<div class="grid">

  <!-- CPU -->
  <div class="card">
    <div class="card-label">⚡ CPU</div>
    <div class="card-value" id="cpu-val">–</div>
    <div class="bar-wrap"><div class="bar" id="cpu-bar"></div></div>
    <div class="bar-meta">
      <span id="cpu-cores">–</span>
      <span id="cpu-freq">–</span>
    </div>
  </div>

  <!-- RAM -->
  <div class="card">
    <div class="card-label">🧠 RAM</div>
    <div class="card-value" id="ram-val">–</div>
    <div class="bar-wrap"><div class="bar" id="ram-bar"></div></div>
    <div class="bar-meta">
      <span id="ram-used">–</span>
      <span id="ram-total">–</span>
    </div>
  </div>

  <!-- Temperatura -->
  <div class="card">
    <div class="card-label">🌡️ Temperatura</div>
    <div class="temp-grid" id="temp-grid">
      <div class="temp-item">
        <div class="temp-label">CPU</div>
        <div class="temp-val" id="temp-cpu">–</div>
      </div>
      <div class="temp-item">
        <div class="temp-label">GPU</div>
        <div class="temp-val" id="temp-gpu">–</div>
      </div>
      <div class="temp-item">
        <div class="temp-label">Uptime</div>
        <div class="temp-val" style="font-size:1rem" id="uptime">–</div>
      </div>
    </div>
  </div>

  <!-- Rede -->
  <div class="card">
    <div class="card-label">🌐 Rede</div>
    <div class="net-row">
      <span class="net-label">▲ Enviado</span>
      <span class="net-val" id="net-sent">–</span>
    </div>
    <div class="net-row">
      <span class="net-label">▼ Recebido</span>
      <span class="net-val" id="net-recv">–</span>
    </div>
    <div class="net-row" style="margin-bottom:0">
      <span class="net-label">IP Local</span>
      <span class="net-val" id="net-ip">–</span>
    </div>
  </div>

</div>

<!-- Discos -->
<div class="card" style="margin-bottom:16px">
  <div class="card-label">💾 Discos</div>
  <table class="disk-table">
    <thead>
      <tr>
        <th>Ponto</th>
        <th>Tipo</th>
        <th>Usado</th>
        <th>Total</th>
        <th>Uso</th>
        <th></th>
      </tr>
    </thead>
    <tbody id="disk-body"></tbody>
  </table>
</div>

<!-- Task Manager -->
<div class="card" style="margin-bottom:16px">
  <div class="tm-header">
    <div class="card-label" style="margin-bottom:0">⚙️ Task Manager</div>
    <input class="tm-search" id="proc-search" placeholder="Filtrar processo..." oninput="filterProcs()">
  </div>
  <div class="tm-tabs">
    <button class="tm-tab active" onclick="setSort('cpu',this)">▼ CPU</button>
    <button class="tm-tab" onclick="setSort('mem',this)">▼ RAM</button>
    <button class="tm-tab" onclick="setSort('pid',this)">PID</button>
    <button class="tm-tab" onclick="setSort('name',this)">Nome</button>
  </div>
  <table class="proc-table">
    <thead>
      <tr>
        <th style="width:52px">PID</th>
        <th>Nome</th>
        <th style="width:60px">CPU %</th>
        <th style="width:60px">RAM %</th>
        <th style="width:90px">RAM</th>
        <th class="ram-bar-cell"></th>
        <th style="width:110px;text-align:right">Ação</th>
      </tr>
    </thead>
    <tbody id="proc-body"></tbody>
  </table>
  <div class="tm-notice" id="proc-count"></div>
</div>

<!-- Ações -->
<div class="actions-section">
  <div class="actions-title">🧹 Limpeza de sistema</div>
  <div class="actions-grid">
    <button class="action-btn" onclick="runAction('drop_caches')">
      <span class="action-icon">🗑️</span>
      <div>
        <div class="action-name">Drop Page Cache</div>
        <div class="action-desc">Liberta page cache, dentries e inodes do kernel</div>
      </div>
    </button>
    <button class="action-btn" onclick="runAction('apt_clean')">
      <span class="action-icon">📦</span>
      <div>
        <div class="action-name">APT Clean</div>
        <div class="action-desc">Remove pacotes .deb em cache do apt</div>
      </div>
    </button>
    <button class="action-btn" onclick="runAction('journalctl_vacuum')">
      <span class="action-icon">📋</span>
      <div>
        <div class="action-name">Vacuum Logs</div>
        <div class="action-desc">Compacta logs do journald para ≤ 100 MB</div>
      </div>
    </button>
    <button class="action-btn" onclick="runAction('tmp_clean')">
      <span class="action-icon">🌪️</span>
      <div>
        <div class="action-name">Limpar /tmp</div>
        <div class="action-desc">Remove ficheiros temporários antigos (&gt; 7 dias)</div>
      </div>
    </button>
    <button class="action-btn" onclick="runAction('thumbnail_clean')">
      <span class="action-icon">🖼️</span>
      <div>
        <div class="action-name">Limpar Miniaturas</div>
        <div class="action-desc">Apaga cache de thumbnails do utilizador</div>
      </div>
    </button>
    <button class="action-btn" onclick="runAction('pip_clean')">
      <span class="action-icon">🐍</span>
      <div>
        <div class="action-name">Pip Cache</div>
        <div class="action-desc">Remove cache de pacotes Python (pip)</div>
      </div>
    </button>
  </div>
  <div id="log"></div>
</div>

<footer>RPi Monitor · atualiza a cada 3 s · <span id="hostname">–</span></footer>

<script>
function barColor(pct) {
  if (pct < 60) return 'var(--green)';
  if (pct < 85) return 'var(--yellow)';
  return 'var(--red)';
}

function colorClass(pct) {
  if (pct < 60) return 'color-ok';
  if (pct < 85) return 'color-warn';
  return 'color-danger';
}

function fmt(bytes) {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024**2) return (bytes/1024).toFixed(1) + ' KB';
  if (bytes < 1024**3) return (bytes/1024**2).toFixed(1) + ' MB';
  return (bytes/1024**3).toFixed(2) + ' GB';
}

async function refresh() {
  try {
    const d = await fetch('/api/stats').then(r => r.json());

    // CPU
    const cp = d.cpu.percent;
    document.getElementById('cpu-val').textContent = cp.toFixed(1) + '%';
    document.getElementById('cpu-val').className = 'card-value ' + colorClass(cp);
    const cb = document.getElementById('cpu-bar');
    cb.style.width = cp + '%'; cb.style.background = barColor(cp);
    document.getElementById('cpu-cores').textContent = d.cpu.cores + ' núcleos';
    document.getElementById('cpu-freq').textContent = d.cpu.freq ? d.cpu.freq.toFixed(0) + ' MHz' : '';

    // RAM
    const rp = d.ram.percent;
    document.getElementById('ram-val').textContent = rp.toFixed(1) + '%';
    document.getElementById('ram-val').className = 'card-value ' + colorClass(rp);
    const rb = document.getElementById('ram-bar');
    rb.style.width = rp + '%'; rb.style.background = barColor(rp);
    document.getElementById('ram-used').textContent = fmt(d.ram.used) + ' usados';
    document.getElementById('ram-total').textContent = fmt(d.ram.total) + ' total';

    // Temp
    const tc = document.getElementById('temp-cpu');
    const tg = document.getElementById('temp-gpu');
    if (d.temp.cpu !== null) {
      tc.textContent = d.temp.cpu.toFixed(1) + '°C';
      tc.className = 'temp-val ' + (d.temp.cpu > 75 ? 'color-danger' : d.temp.cpu > 60 ? 'color-warn' : 'color-ok');
    } else tc.textContent = 'N/D';
    if (d.temp.gpu !== null) {
      tg.textContent = d.temp.gpu.toFixed(1) + '°C';
    } else tg.textContent = 'N/D';

    // Uptime
    const up = d.uptime;
    const h = Math.floor(up/3600), m = Math.floor((up%3600)/60);
    document.getElementById('uptime').textContent = h + 'h ' + m + 'm';
    document.getElementById('hostname').textContent = d.hostname;

    // Rede
    document.getElementById('net-sent').textContent = fmt(d.net.bytes_sent);
    document.getElementById('net-recv').textContent = fmt(d.net.bytes_recv);
    document.getElementById('net-ip').textContent = d.net.ip || '–';

    // Discos
    const db = document.getElementById('disk-body');
    db.innerHTML = d.disks.map(disk => {
      const pct = disk.percent;
      return `<tr>
        <td>${disk.mountpoint}</td>
        <td style="color:var(--muted)">${disk.fstype}</td>
        '<td >' + fmt(disk.used) + '</td>' +
        '<td style="font-family:monospace;color:var(--muted)">' + fmt(disk.total) + '</td>' +
        <td style="font-family:monospace" class="${colorClass(pct)}">${pct.toFixed(1)}%</td>
        <td><div class="mini-bar-wrap"><div class="mini-bar" style="width:${pct}%;background:${barColor(pct)}"></div></div></td>
      </tr>`;
    }).join('');

    // Task Manager
    allProcs = d.processes;
    renderProcs();

    document.getElementById('last-update').textContent =
      new Date().toLocaleTimeString('pt-PT');

  } catch(e) { console.error(e); }
}

async function runAction(action) {
  const log = document.getElementById('log');
  log.style.display = 'block';
  log.textContent = '⟳ A executar ' + action + '...';
  const btns = document.querySelectorAll('.action-btn');
  btns.forEach(b => b.disabled = true);
  try {
    const r = await fetch('/api/action/' + action, {method:'POST'});
    const d = await r.json();
    log.textContent = (d.success ? '✓ ' : '✗ ') + d.output;
  } catch(e) {
    log.textContent = '✗ Erro: ' + e;
  }
  btns.forEach(b => b.disabled = false);
  refresh();
}

// SSE — ligacao persistente ao servidor
let allProcs = [];
let sortKey = 'cpu';
let filterStr = '';
let sseOk = false;

function connectSSE() {
  const es = new EventSource('/api/stream');

  es.onopen = () => {
    sseOk = true;
    document.querySelector('.pulse-dot').style.background = 'var(--green)';
  };

  es.onmessage = (e) => {
    try { applyData(JSON.parse(e.data)); } catch(_) {}
  };

  es.onerror = () => {
    sseOk = false;
    document.querySelector('.pulse-dot').style.background = 'var(--red)';
    es.close();
    // Reconecta apos 3s
    setTimeout(connectSSE, 3000);
  };
}

function applyData(d) {
  // CPU
  const cp = d.cpu.percent;
  document.getElementById('cpu-val').textContent = cp.toFixed(1) + '%';
  document.getElementById('cpu-val').className = 'card-value ' + colorClass(cp);
  const cb = document.getElementById('cpu-bar');
  cb.style.width = cp + '%'; cb.style.background = barColor(cp);
  document.getElementById('cpu-cores').textContent = d.cpu.cores + ' nucleos';
  document.getElementById('cpu-freq').textContent = d.cpu.freq ? d.cpu.freq.toFixed(0) + ' MHz' : '';

  // RAM
  const rp = d.ram.percent;
  document.getElementById('ram-val').textContent = rp.toFixed(1) + '%';
  document.getElementById('ram-val').className = 'card-value ' + colorClass(rp);
  const rb = document.getElementById('ram-bar');
  rb.style.width = rp + '%'; rb.style.background = barColor(rp);
  document.getElementById('ram-used').textContent = fmt(d.ram.used) + ' usados';
  document.getElementById('ram-total').textContent = fmt(d.ram.total) + ' total';

  // Temp
  const tc = document.getElementById('temp-cpu');
  const tg = document.getElementById('temp-gpu');
  if (d.temp.cpu !== null) {
    tc.textContent = d.temp.cpu.toFixed(1) + 'C';
    tc.className = 'temp-val ' + (d.temp.cpu > 75 ? 'color-danger' : d.temp.cpu > 60 ? 'color-warn' : 'color-ok');
  } else tc.textContent = 'N/D';
  if (d.temp.gpu !== null) {
    tg.textContent = d.temp.gpu.toFixed(1) + 'C';
  } else tg.textContent = 'N/D';

  // Uptime
  const up = d.uptime;
  const h = Math.floor(up/3600), m = Math.floor((up%3600)/60);
  document.getElementById('uptime').textContent = h + 'h ' + m + 'm';
  document.getElementById('hostname').textContent = d.hostname;

  // Rede
  document.getElementById('net-sent').textContent = fmt(d.net.bytes_sent);
  document.getElementById('net-recv').textContent = fmt(d.net.bytes_recv);
  document.getElementById('net-ip').textContent = d.net.ip || '-';

  // Discos
  const db = document.getElementById('disk-body');
  db.innerHTML = d.disks.map(disk => {
    const pct = disk.percent;
    return '<tr>' +
      '<td>' + disk.mountpoint + '</td>' +
      '<td style="color:var(--muted)">' + disk.fstype + '</td>' +
      '<td style="font-family:monospace">' + fmt(disk.used) + '</td>' +
      '<td style="font-family:monospace;color:var(--muted)">' + fmt(disk.total) + '</td>' +
      '<td style="font-family:monospace" class="' + colorClass(pct) + '">' + pct.toFixed(1) + '%</td>' +
      '<td><div class="mini-bar-wrap"><div class="mini-bar" style="width:' + pct + '%;background:' + barColor(pct) + '"></div></div></td>' +
      '</tr>';
  }).join('');

  // Task Manager
  allProcs = d.processes;
  renderProcs();

  document.getElementById('last-update').textContent = new Date().toLocaleTimeString('pt-PT');
}

connectSSE();
  sortKey = key;
  document.querySelectorAll('.tm-tab').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  renderProcs();


function filterProcs() {
  filterStr = document.getElementById('proc-search').value.toLowerCase();
  renderProcs();
}

function renderProcs() {
  let procs = [...allProcs];
  if (filterStr) procs = procs.filter(p => p.name.toLowerCase().includes(filterStr) || String(p.pid).includes(filterStr));
  procs.sort((a, b) => {
    if (sortKey === 'name') return a.name.localeCompare(b.name);
    if (sortKey === 'pid') return a.pid - b.pid;
    return b[sortKey] - a[sortKey];
  });
  const pb = document.getElementById('proc-body');
  pb.innerHTML = procs.map(p => {
    const memPct = p.mem.toFixed(1);
    const memAbs = fmt(p.mem_bytes || 0);
    return `<tr>
      <td style="color:var(--muted);font-family:JetBrains Mono,monospace;font-size:.72rem">${p.pid}</td>
      <td style="font-weight:500;max-width:160px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${p.name}">${p.name}</td>
      <td class="${colorClass(p.cpu)}" style="font-family:JetBrains Mono,monospace">${p.cpu.toFixed(1)}%</td>
      <td class="${colorClass(p.mem)}" style="font-family:JetBrains Mono,monospace">${memPct}%</td>
      <td style="color:var(--muted);font-family:JetBrains Mono,monospace;font-size:.72rem">${memAbs}</td>
      <td><div class="mini-bar-wrap" style="width:60px"><div class="mini-bar" style="width:${Math.min(p.mem*5,100)}%;background:${barColor(p.mem*5)}"></div></div></td>
      <td style="text-align:right">
        <button class="kill-btn" onclick="killProc(${p.pid},'term')" title="Terminar (SIGTERM)">term</button>
        <button class="kill-btn force" onclick="killProc(${p.pid},'kill')" title="Forcar saida (SIGKILL)">kill -9</button>
      </td>
    </tr>`;
  }).join('');
  document.getElementById('proc-count').textContent = procs.length + ' processos' + (filterStr ? ' (filtrado)' : '');
}

async function killProc(pid, mode) {
  if (!confirm((mode === 'kill' ? 'SIGKILL (forcado)' : 'SIGTERM') + ' ao processo ' + pid + '?')) return;
  const log = document.getElementById('log');
  log.style.display = 'block';
  log.textContent = 'A enviar sinal ao PID ' + pid + '...';
  try {
    const r = await fetch('/api/kill/' + pid + '?mode=' + mode, {method: 'POST'});
    const d = await r.json();
    log.textContent = (d.success ? 'OK  ' : 'ERRO  ') + d.output;
  } catch(e) {
    log.textContent = 'Erro: ' + e;
  }
  setTimeout(() => {}, 800);
}
</script>
</body>
</html>'''


@app.route('/')
def index():
    return render_template_string(HTML)


@app.route('/api/stream')
def stream():
    """SSE — envia dados sempre que ha atualizacao."""
    def generate():
        last_sent = {}
        yield "retry: 2000\n\n"  # reconecta em 2s se cair
        while True:
            with _snapshot_lock:
                data = dict(_last_snapshot)
            if data and data != last_sent:
                last_sent = data
                yield f"data: {json.dumps(data)}\n\n"
            time.sleep(0.5)  # verifica mudancas a cada 500ms
    return Response(generate(), mimetype='text/event-stream',
                    headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})


@app.route('/api/stats')
def stats():
    """Endpoint REST mantido para compatibilidade."""
    with _snapshot_lock:
        data = dict(_last_snapshot)
    return jsonify(data) if data else jsonify({'error': 'A aguardar dados...'}), 503


ACTIONS = {
    'drop_caches': {
        'cmd': 'sync && echo 3 > /proc/sys/vm/drop_caches',
        'desc': 'Drop page cache',
        'shell': True,
    },
    'apt_clean': {
        'cmd': ['apt-get', 'clean', '-y'],
        'shell': False,
    },
    'journalctl_vacuum': {
        'cmd': 'journalctl --vacuum-size=100M',
        'shell': True,
    },
    'tmp_clean': {
        'cmd': 'find /tmp -type f -atime +7 -delete 2>/dev/null; echo "Done"',
        'shell': True,
    },
    'thumbnail_clean': {
        'cmd': 'rm -rf ~/.cache/thumbnails/* 2>/dev/null; echo "Done"',
        'shell': True,
    },
    'pip_clean': {
        'cmd': 'pip cache purge 2>&1 || pip3 cache purge 2>&1 || echo "Sem cache pip"',
        'shell': True,
    },
}


@app.route('/api/action/<name>', methods=['POST'])
def run_action(name):
    if name not in ACTIONS:
        return jsonify({'success': False, 'output': 'Ação desconhecida'}), 400
    action = ACTIONS[name]
    try:
        result = subprocess.run(
            action['cmd'],
            shell=action.get('shell', False),
            capture_output=True,
            text=True,
            timeout=30
        )
        output = (result.stdout + result.stderr).strip() or 'Concluído sem saída.'
        return jsonify({'success': result.returncode == 0, 'output': output})
    except subprocess.TimeoutExpired:
        return jsonify({'success': False, 'output': 'Timeout ao executar comando.'})
    except Exception as e:
        return jsonify({'success': False, 'output': str(e)})


@app.route('/api/kill/<int:pid>', methods=['POST'])
def kill_process(pid):
    from flask import request
    import signal
    mode = request.args.get('mode', 'term')
    # Protect critical system processes
    protected = {1, os.getpid()}
    if pid in protected:
        return jsonify({'success': False, 'output': 'Processo protegido, nao pode ser terminado.'})
    try:
        p = psutil.Process(pid)
        name = p.name()
        sig = signal.SIGKILL if mode == 'kill' else signal.SIGTERM
        p.send_signal(sig)
        return jsonify({'success': True, 'output': f'Sinal {"SIGKILL" if mode == "kill" else "SIGTERM"} enviado ao processo {name} (PID {pid}).'})
    except psutil.NoSuchProcess:
        return jsonify({'success': False, 'output': f'Processo {pid} nao encontrado.'})
    except psutil.AccessDenied:
        return jsonify({'success': False, 'output': f'Acesso negado ao processo {pid}. Corre a app como root.'})
    except Exception as e:
        return jsonify({'success': False, 'output': str(e)})


if __name__ == '__main__':
    app.run(host='127.0.0.1', port=8080, debug=False)
