#!/usr/bin/env python3
"""
Whale Dashboard — Flask app con tracking de precios 24h
"""
from flask import Flask, jsonify, render_template_string, request
import sqlite3
import os

app = Flask(__name__)
DB_PATH = os.getenv("DB_PATH", "/data/signals.db")

def get_signals(limit=500, pair=None, side=None):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    query = "SELECT * FROM signals WHERE 1=1"
    params = []
    if pair:
        query += " AND pair LIKE ?"
        params.append(f"%{pair}%")
    if side:
        query += " AND side = ?"
        params.append(side)
    query += " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_stats():
    conn = sqlite3.connect(DB_PATH)
    stats = {}
    stats['total']    = conn.execute("SELECT COUNT(*) FROM signals").fetchone()[0]
    stats['buys']     = conn.execute("SELECT COUNT(*) FROM signals WHERE side='b'").fetchone()[0]
    stats['sells']    = conn.execute("SELECT COUNT(*) FROM signals WHERE side='s'").fetchone()[0]
    stats['top_pairs'] = [dict(r) for r in conn.execute(
        "SELECT pair, COUNT(*) as count FROM signals GROUP BY pair ORDER BY count DESC LIMIT 10"
    ).fetchall()]
    stats['avg_diff'] = conn.execute("SELECT ROUND(AVG(price_diff_pct),2) FROM signals").fetchone()[0]
    stats['avg_vol']  = conn.execute("SELECT ROUND(AVG(volume_eur),2) FROM signals").fetchone()[0]
    # Señales con tracking completado (al menos 1 punto)
    stats['tracked']  = conn.execute(
        "SELECT COUNT(DISTINCT signal_id) FROM price_tracking"
    ).fetchone()[0]
    conn.close()
    return stats

def get_tracking(signal_id):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT minutes, price, pct_change, timestamp FROM price_tracking WHERE signal_id=? ORDER BY minutes",
        (signal_id,)
    ).fetchall()
    signal = conn.execute("SELECT * FROM signals WHERE id=?", (signal_id,)).fetchone()
    conn.close()
    return {
        "signal": dict(signal) if signal else {},
        "tracking": [dict(r) for r in rows]
    }

def get_signal_results():
    """Calcula resultado final de cada señal con tracking."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("""
        SELECT s.id, s.pair, s.side, s.timestamp, s.price_diff_pct, s.volume_eur,
               pt.pct_change as final_change,
               pt.minutes as final_minutes
        FROM signals s
        JOIN price_tracking pt ON pt.signal_id = s.id
        WHERE pt.minutes = (
            SELECT MAX(minutes) FROM price_tracking WHERE signal_id = s.id
        )
        ORDER BY s.id DESC
        LIMIT 200
    """).fetchall()
    conn.close()
    return [dict(r) for r in rows]

HTML = """
<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>🐋 Whale Dashboard</title>
<link href="https://fonts.googleapis.com/css2?family=Space+Mono:wght@400;700&family=Syne:wght@400;700;800&display=swap" rel="stylesheet">
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.0/chart.umd.min.js"></script>
<style>
  :root {
    --bg: #080c14;
    --surface: #0d1420;
    --border: #1a2535;
    --accent: #00d4ff;
    --green: #00ff88;
    --red: #ff4466;
    --text: #c8d8e8;
    --muted: #4a6080;
  }
  * { margin:0; padding:0; box-sizing:border-box; }
  body {
    background: var(--bg);
    color: var(--text);
    font-family: 'Space Mono', monospace;
    min-height: 100vh;
    background-image: radial-gradient(ellipse at 20% 20%, #001830 0%, transparent 60%),
                      radial-gradient(ellipse at 80% 80%, #001020 0%, transparent 60%);
  }
  header {
    padding: 1.5rem 2rem;
    border-bottom: 1px solid var(--border);
    display: flex;
    align-items: center;
    gap: 1rem;
  }
  header h1 { font-family:'Syne',sans-serif; font-size:1.6rem; font-weight:800; color:var(--accent); }
  header span { color:var(--muted); font-size:0.75rem; }

  /* TABS */
  .tabs {
    display: flex;
    gap: 0;
    border-bottom: 1px solid var(--border);
    padding: 0 2rem;
  }
  .tab {
    padding: 0.75rem 1.5rem;
    cursor: pointer;
    font-size: 0.78rem;
    color: var(--muted);
    border-bottom: 2px solid transparent;
    transition: all 0.2s;
  }
  .tab.active { color: var(--accent); border-bottom-color: var(--accent); }
  .tab-content { display: none; }
  .tab-content.active { display: block; }

  /* STATS */
  .stats {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(130px, 1fr));
    gap: 1rem;
    padding: 1.5rem 2rem;
    border-bottom: 1px solid var(--border);
  }
  .stat { background:var(--surface); border:1px solid var(--border); border-radius:8px; padding:1rem; }
  .stat-label { font-size:0.62rem; color:var(--muted); text-transform:uppercase; letter-spacing:0.1em; }
  .stat-value { font-size:1.5rem; font-weight:700; font-family:'Syne',sans-serif; color:var(--accent); margin-top:0.2rem; }

  /* TOP PAIRS */
  .top-pairs { padding:1rem 2rem; border-bottom:1px solid var(--border); }
  .top-pairs h3 { font-size:0.65rem; color:var(--muted); text-transform:uppercase; letter-spacing:0.1em; margin-bottom:0.6rem; }
  .pair-bars { display:flex; flex-wrap:wrap; gap:0.4rem; }
  .pair-chip {
    background:var(--surface); border:1px solid var(--border); border-radius:4px;
    padding:0.2rem 0.5rem; font-size:0.7rem; cursor:pointer; transition:all 0.15s;
  }
  .pair-chip:hover { border-color:var(--accent); color:var(--accent); }
  .count { color:var(--muted); margin-left:0.3rem; }

  /* CONTROLS */
  .controls {
    padding:1rem 2rem; display:flex; gap:0.75rem; flex-wrap:wrap; align-items:center;
    border-bottom:1px solid var(--border);
  }
  input, select {
    background:var(--surface); border:1px solid var(--border); color:var(--text);
    padding:0.45rem 0.7rem; border-radius:6px; font-family:'Space Mono',monospace;
    font-size:0.78rem; outline:none;
  }
  input:focus, select:focus { border-color:var(--accent); }
  button {
    background:var(--accent); color:#000; border:none; padding:0.45rem 1rem;
    border-radius:6px; font-family:'Syne',sans-serif; font-weight:700;
    font-size:0.78rem; cursor:pointer; transition:opacity 0.2s;
  }
  button:hover { opacity:0.8; }
  .btn-ghost {
    background:transparent; border:1px solid var(--border); color:var(--muted); font-size:0.7rem;
  }
  .btn-ghost:hover { border-color:var(--accent); color:var(--accent); opacity:1; }

  /* TABLE */
  .table-wrap { overflow-x:auto; padding-bottom:2rem; }
  table { width:100%; border-collapse:collapse; font-size:0.76rem; }
  th {
    text-align:left; padding:0.55rem 1rem; color:var(--muted); font-size:0.62rem;
    text-transform:uppercase; letter-spacing:0.08em; border-bottom:1px solid var(--border);
    position:sticky; top:0; background:var(--bg);
  }
  td { padding:0.5rem 1rem; border-bottom:1px solid #0f1a28; }
  tr:hover td { background:var(--surface); }
  .buy  { color:var(--green); font-weight:700; }
  .sell { color:var(--red);   font-weight:700; }
  .pair-tag {
    background:#0d1e30; border:1px solid #1a3050; border-radius:4px;
    padding:0.12rem 0.35rem; font-size:0.68rem; color:var(--accent);
  }
  .pos { color:var(--green); }
  .neg { color:var(--red); }
  .vol { color:#88aacc; }
  .btn-chart {
    background:transparent; border:1px solid var(--muted); color:var(--muted);
    padding:0.15rem 0.5rem; border-radius:4px; font-size:0.65rem; cursor:pointer;
    font-family:'Space Mono',monospace;
  }
  .btn-chart:hover { border-color:var(--accent); color:var(--accent); }
  #count { color:var(--muted); font-size:0.73rem; }

  /* MODAL */
  .modal-overlay {
    display:none; position:fixed; inset:0; background:rgba(0,0,0,0.85);
    z-index:1000; align-items:center; justify-content:center;
  }
  .modal-overlay.open { display:flex; }
  .modal {
    background:var(--surface); border:1px solid var(--border); border-radius:12px;
    padding:1.5rem; width:90%; max-width:700px; position:relative;
  }
  .modal h2 { font-family:'Syne',sans-serif; font-size:1.1rem; color:var(--accent); margin-bottom:0.3rem; }
  .modal-meta { font-size:0.7rem; color:var(--muted); margin-bottom:1rem; }
  .modal-close {
    position:absolute; top:1rem; right:1rem; background:transparent;
    border:1px solid var(--border); color:var(--muted); width:28px; height:28px;
    border-radius:50%; cursor:pointer; font-size:1rem; display:flex;
    align-items:center; justify-content:center;
  }
  .modal-close:hover { border-color:var(--red); color:var(--red); opacity:1; }
  .chart-container { position:relative; height:280px; }
  .no-data { text-align:center; color:var(--muted); padding:3rem; font-size:0.8rem; }
  .result-badge {
    display:inline-block; padding:0.2rem 0.6rem; border-radius:4px;
    font-size:0.7rem; font-weight:700; margin-left:0.5rem;
  }
  .result-pos { background:#00ff8820; color:var(--green); border:1px solid var(--green); }
  .result-neg { background:#ff446620; color:var(--red);   border:1px solid var(--red); }

  /* RESULTS TAB */
  .results-info { padding:1rem 2rem; color:var(--muted); font-size:0.75rem; border-bottom:1px solid var(--border); }
</style>
</head>
<body>

<header>
  <div>
    <h1>🐋 Whale Dashboard</h1>
    <span id="lastUpdate">Cargando...</span>
  </div>
  <button class="btn-ghost" onclick="loadAll()">↻ Actualizar</button>
</header>

<div class="stats" id="stats"></div>

<div class="top-pairs">
  <h3>Pares más activos</h3>
  <div class="pair-bars" id="topPairs"></div>
</div>

<!-- TABS -->
<div class="tabs">
  <div class="tab active" onclick="switchTab('signals')">📋 Señales</div>
  <div class="tab" onclick="switchTab('results')">📊 Resultados 24h</div>
</div>

<!-- TAB SEÑALES -->
<div class="tab-content active" id="tab-signals">
  <div class="controls">
    <input type="text" id="filterPair" placeholder="Filtrar par (ej: BTC)" onkeyup="if(event.key==='Enter') loadSignals()">
    <select id="filterSide" onchange="loadSignals()">
      <option value="">Todos</option>
      <option value="b">🍏 Buy</option>
      <option value="s">🍎 Sell</option>
    </select>
    <select id="filterLimit" onchange="loadSignals()">
      <option value="100">Últimas 100</option>
      <option value="250">Últimas 250</option>
      <option value="500" selected>Últimas 500</option>
    </select>
    <button onclick="loadSignals()">Buscar</button>
    <span id="count"></span>
  </div>
  <div class="table-wrap">
    <table>
      <thead>
        <tr>
          <th>#</th>
          <th>Fecha</th>
          <th>Par</th>
          <th>Lado</th>
          <th>Diff %</th>
          <th>Entrada</th>
          <th>Vol EUR</th>
          <th>Trades</th>
          <th>Chart</th>
        </tr>
      </thead>
      <tbody id="tbody"></tbody>
    </table>
  </div>
</div>

<!-- TAB RESULTADOS -->
<div class="tab-content" id="tab-results">
  <div class="results-info">
    Señales con tracking completado — muestra el % de cambio al final del periodo de seguimiento
  </div>
  <div class="table-wrap">
    <table>
      <thead>
        <tr>
          <th>#</th>
          <th>Fecha</th>
          <th>Par</th>
          <th>Lado</th>
          <th>Diff señal</th>
          <th>Vol EUR</th>
          <th>Resultado</th>
          <th>Horas seguidas</th>
          <th>Chart</th>
        </tr>
      </thead>
      <tbody id="tbody-results"></tbody>
    </table>
  </div>
</div>

<!-- MODAL GRÁFICA -->
<div class="modal-overlay" id="modal">
  <div class="modal">
    <button class="modal-close" onclick="closeModal()">×</button>
    <h2 id="modal-title">—</h2>
    <div class="modal-meta" id="modal-meta"></div>
    <div class="chart-container">
      <canvas id="priceChart"></canvas>
    </div>
    <div id="no-data" class="no-data" style="display:none">
      ⏳ Sin datos de tracking aún — el seguimiento empieza 5 minutos después de la señal
    </div>
  </div>
</div>

<script>
let chartInstance = null;

function fmt(n) {
  if (!n && n !== 0) return '—';
  if (Math.abs(n) >= 1e6) return (n/1e6).toFixed(2) + 'M';
  if (Math.abs(n) >= 1e3) return (n/1e3).toFixed(2) + 'K';
  return parseFloat(n).toFixed(2);
}

function switchTab(tab) {
  document.querySelectorAll('.tab').forEach((t,i) => t.classList.toggle('active', ['signals','results'][i] === tab));
  document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
  document.getElementById('tab-' + tab).classList.add('active');
  if (tab === 'results') loadResults();
}

async function loadAll() {
  await loadStats();
  await loadSignals();
  document.getElementById('lastUpdate').textContent = 'Actualizado: ' + new Date().toLocaleTimeString();
}

async function loadStats() {
  const r = await fetch('/api/stats');
  const s = await r.json();
  document.getElementById('stats').innerHTML = `
    <div class="stat"><div class="stat-label">Total señales</div><div class="stat-value">${s.total}</div></div>
    <div class="stat"><div class="stat-label">Compras 🍏</div><div class="stat-value" style="color:var(--green)">${s.buys}</div></div>
    <div class="stat"><div class="stat-label">Ventas 🍎</div><div class="stat-value" style="color:var(--red)">${s.sells}</div></div>
    <div class="stat"><div class="stat-label">Con tracking</div><div class="stat-value" style="color:#ffaa00">${s.tracked}</div></div>
    <div class="stat"><div class="stat-label">Diff media</div><div class="stat-value">${s.avg_diff}%</div></div>
    <div class="stat"><div class="stat-label">Vol medio €</div><div class="stat-value">${fmt(s.avg_vol)}</div></div>
  `;
  const chips = s.top_pairs.map(p =>
    `<div class="pair-chip" onclick="filterByPair('${p.pair}')">${p.pair}<span class="count">${p.count}</span></div>`
  ).join('');
  document.getElementById('topPairs').innerHTML = chips;
}

function filterByPair(pair) {
  document.getElementById('filterPair').value = pair.replace('/','');
  switchTab('signals');
  loadSignals();
}

async function loadSignals() {
  const pair  = document.getElementById('filterPair').value;
  const side  = document.getElementById('filterSide').value;
  const limit = document.getElementById('filterLimit').value;
  const r     = await fetch(`/api/signals?pair=${pair}&side=${side}&limit=${limit}`);
  const data  = await r.json();
  document.getElementById('count').textContent = `${data.length} señales`;

  const rows = data.map(s => {
    const side  = s.side === 'b' ? '<span class="buy">🍏 BUY</span>' : '<span class="sell">🍎 SELL</span>';
    const diff  = s.price_diff_pct >= 0
      ? `<span class="pos">+${s.price_diff_pct}%</span>`
      : `<span class="neg">${s.price_diff_pct}%</span>`;
    const date  = s.timestamp.replace('T',' ').substring(0,19);
    return `<tr>
      <td style="color:var(--muted)">#${s.id}</td>
      <td style="color:var(--muted);font-size:0.7rem">${date}</td>
      <td><span class="pair-tag">${s.pair}</span></td>
      <td>${side}</td>
      <td>${diff}</td>
      <td class="vol" style="font-size:0.7rem">${parseFloat(s.price_to).toPrecision(4)}</td>
      <td class="vol">${fmt(s.volume_eur)}€</td>
      <td style="color:var(--muted)">${s.num_trades}</td>
      <td><button class="btn-chart" onclick="openChart(${s.id},'${s.pair}','${s.side}',${s.price_to})">📈</button></td>
    </tr>`;
  }).join('');

  document.getElementById('tbody').innerHTML = rows ||
    '<tr><td colspan="9" style="text-align:center;color:var(--muted);padding:2rem">No hay señales</td></tr>';
}

async function loadResults() {
  const r    = await fetch('/api/results');
  const data = await r.json();

  const rows = data.map(s => {
    const side   = s.side === 'b' ? '<span class="buy">🍏 BUY</span>' : '<span class="sell">🍎 SELL</span>';
    const diff   = s.price_diff_pct >= 0 ? `<span class="pos">+${s.price_diff_pct}%</span>` : `<span class="neg">${s.price_diff_pct}%</span>`;
    const result = s.final_change >= 0
      ? `<span class="result-badge result-pos">+${s.final_change}%</span>`
      : `<span class="result-badge result-neg">${s.final_change}%</span>`;
    const hours  = Math.round(s.final_minutes / 60);
    const date   = s.timestamp.replace('T',' ').substring(0,16);
    return `<tr>
      <td style="color:var(--muted)">#${s.id}</td>
      <td style="color:var(--muted);font-size:0.7rem">${date}</td>
      <td><span class="pair-tag">${s.pair}</span></td>
      <td>${side}</td>
      <td>${diff}</td>
      <td class="vol">${fmt(s.volume_eur)}€</td>
      <td>${result}</td>
      <td style="color:var(--muted)">${hours}h</td>
      <td><button class="btn-chart" onclick="openChart(${s.id},'${s.pair}','${s.side}',null)">📈</button></td>
    </tr>`;
  }).join('');

  document.getElementById('tbody-results').innerHTML = rows ||
    '<tr><td colspan="9" style="text-align:center;color:var(--muted);padding:2rem">Aún no hay señales con tracking completado</td></tr>';
}

async function openChart(signalId, pair, side, entryPrice) {
  document.getElementById('modal').classList.add('open');
  document.getElementById('modal-title').textContent = `${pair} — Señal #${signalId}`;
  document.getElementById('modal-meta').textContent = 'Cargando datos...';
  document.getElementById('no-data').style.display = 'none';

  if (chartInstance) { chartInstance.destroy(); chartInstance = null; }

  const r    = await fetch(`/api/tracking/${signalId}`);
  const data = await r.json();
  const pts  = data.tracking;
  const sig  = data.signal;

  const sideLabel = sig.side === 'b' ? '🍏 BUY' : '🍎 SELL';
  document.getElementById('modal-meta').textContent =
    `${sideLabel} | Entrada: ${parseFloat(sig.price_to).toPrecision(5)} | Vol: ${fmt(sig.volume_eur)}€ | ${sig.timestamp.substring(0,19)}`;

  if (!pts || pts.length === 0) {
    document.getElementById('no-data').style.display = 'block';
    document.getElementById('priceChart').style.display = 'none';
    return;
  }

  document.getElementById('priceChart').style.display = 'block';

  const labels = pts.map(p => `+${p.minutes}min`);
  const prices = pts.map(p => p.price);
  const pcts   = pts.map(p => p.pct_change);
  const entry  = sig.price_to;

  const color = pcts[pcts.length-1] >= 0 ? '#00ff88' : '#ff4466';

  chartInstance = new Chart(document.getElementById('priceChart'), {
    type: 'line',
    data: {
      labels,
      datasets: [
        {
          label: 'Precio',
          data: prices,
          borderColor: color,
          backgroundColor: color + '15',
          borderWidth: 2,
          pointRadius: 0,
          tension: 0.3,
          fill: true,
          yAxisID: 'y'
        },
        {
          label: '% cambio',
          data: pcts,
          borderColor: '#00d4ff',
          borderWidth: 1,
          borderDash: [4,4],
          pointRadius: 0,
          tension: 0.3,
          fill: false,
          yAxisID: 'y2'
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { labels: { color: '#4a6080', font: { family: 'Space Mono', size: 10 } } },
        tooltip: {
          backgroundColor: '#0d1420',
          borderColor: '#1a2535',
          borderWidth: 1,
          titleColor: '#c8d8e8',
          bodyColor: '#c8d8e8'
        }
      },
      scales: {
        x: { ticks: { color:'#4a6080', font:{size:9}, maxTicksLimit:12 }, grid:{color:'#0f1a28'} },
        y: { ticks: { color:'#00ff88', font:{size:9} }, grid:{color:'#0f1a28'}, position:'left' },
        y2: { ticks: { color:'#00d4ff', font:{size:9} }, grid:{display:false}, position:'right' }
      }
    }
  });
}

function closeModal() {
  document.getElementById('modal').classList.remove('open');
  if (chartInstance) { chartInstance.destroy(); chartInstance = null; }
}

document.getElementById('modal').addEventListener('click', e => {
  if (e.target === document.getElementById('modal')) closeModal();
});

loadAll();
setInterval(loadAll, 30000);
</script>
</body>
</html>
"""

@app.route('/')
def index():
    return render_template_string(HTML)

@app.route('/api/signals')
def api_signals():
    pair  = request.args.get('pair', '')
    side  = request.args.get('side', '')
    limit = int(request.args.get('limit', 500))
    return jsonify(get_signals(limit, pair or None, side or None))

@app.route('/api/stats')
def api_stats():
    return jsonify(get_stats())

@app.route('/api/tracking/<int:signal_id>')
def api_tracking(signal_id):
    return jsonify(get_tracking(signal_id))

@app.route('/api/results')
def api_results():
    return jsonify(get_signal_results())

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=False)
