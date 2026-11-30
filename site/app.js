/* Harga Pangan dashboard. No build step. Only dependency: vendor/uPlot (MIT). */
(function () {
  'use strict';

  /* ---- data location --------------------------------------------------
     Production: ./data/ (generated daily next to this page).
     Local preview: add ?data=sample to the URL. There is NO silent fallback:
     if ./data/ fails, the page shows an error, never the sample. */
  var BASE = new URLSearchParams(location.search).get('data') === 'sample' ? 'sample/' : 'data/';
  var STALE_AFTER_DAYS = 5;  // weekend + a holiday is normal; more than this is suspicious
  var GAP_DAYS = 5;          // break chart lines across a calendar gap longer than this

  /* ---- helpers ------------------------------------------------------ */
  var $ = function (id) { return document.getElementById(id); };
  var nf0 = new Intl.NumberFormat('id-ID', { maximumFractionDigits: 0 });
  var nf1 = new Intl.NumberFormat('id-ID', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  var nf2 = new Intl.NumberFormat('id-ID', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  var dfLong = new Intl.DateTimeFormat('id-ID', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });
  var dfDate = new Intl.DateTimeFormat('id-ID', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });
  var dfDay = new Intl.DateTimeFormat('id-ID', { day: 'numeric', month: 'short', timeZone: 'UTC' });
  var dfMon = new Intl.DateTimeFormat('id-ID', { month: 'short', year: '2-digit', timeZone: 'UTC' });
  var dfYear = new Intl.DateTimeFormat('id-ID', { year: 'numeric', timeZone: 'UTC' });
  var MINUS = '−';

  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function secs(d) { return Date.parse(d + 'T00:00:00Z') / 1000; }
  function dt(d) { return new Date(secs(d) * 1000); }
  function rp(n) { return n == null ? '–' : 'Rp ' + nf0.format(n); }
  function ratio(n) { return n == null ? '–' : nf2.format(n) + '×'; }
  function signed(n, f) { return (n > 0 ? '+' : n < 0 ? MINUS : '') + f.format(Math.abs(n)); }
  function cssVar(n) { return getComputedStyle(document.documentElement).getPropertyValue(n).trim(); }
  function rgba(hex, a) {
    var m = /^#([0-9a-f]{6})$/i.exec(hex);
    if (!m) return hex;
    var v = parseInt(m[1], 16);
    return 'rgba(' + (v >> 16) + ',' + ((v >> 8) & 255) + ',' + (v & 255) + ',' + a + ')';
  }
  function narrow() { return matchMedia('(max-width: 959px)').matches; }

  function getJSON(file) {
    return fetch(BASE + file, { cache: 'no-cache' }).then(function (r) {
      if (!r.ok) throw new Error(file + ': HTTP ' + r.status);
      return r.json();
    });
  }

  /* ---- state -------------------------------------------------------- */
  var index = null, cur = null;  // cur = {c, sp, sel, sort, charts[]}
  var cache = {};
  var token = 0;
  var vis = { modern: false, wholesale: false };  // secondary series stay opt-in

  /* ---- boot --------------------------------------------------------- */
  function applyTheme(t) {
    document.documentElement.dataset.theme = t;
    var b = $('theme');
    b.textContent = t === 'dark' ? 'Mode terang' : 'Mode gelap';
    b.setAttribute('aria-pressed', String(t === 'dark'));
  }
  $('theme').addEventListener('click', function () {
    var t = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    try { localStorage.setItem('hp-theme', t); } catch (e) {}
    applyTheme(t);
    if (cur && cur.sp) mountCharts();
  });
  applyTheme(document.documentElement.dataset.theme);
  if (BASE === 'sample/') $('mode-banner').hidden = false;

  function setAlert(title, body, retry) {
    var a = $('alert');
    if (!title) { a.hidden = true; a.innerHTML = ''; return; }
    a.hidden = false;
    a.innerHTML = '<strong>' + esc(title) + '</strong>' + esc(body) +
      (retry ? '<br><button type="button" class="btn" id="retry">Coba lagi</button>' : '');
    if (retry) $('retry').addEventListener('click', retry);
  }

  function loadIndex() {
    setAlert(null);
    $('view').innerHTML = '<p class="empty">Memuat data…</p>';
    getJSON('index.json').then(function (j) {
      if (!j || !Array.isArray(j.commodities) || !j.commodities.length) throw new Error('index.json: bentuk tidak dikenal');
      index = j;
      // attribution and downloads: verbatim from the file
      $('attribution').textContent = j.attribution || '';
      var dl = j.downloads || {};
      var names = Object.keys(dl);
      if (names.length) {
        $('downloads').innerHTML = names.map(function (n) {
          return '<li><a href="' + esc(dl[n]) + '" rel="noopener">' + esc(n) + '</a></li>';
        }).join('');
      }
      $('stamp').hidden = false;
      $('updated').textContent = dfDate.format(dt(j.updated));
      $('updated').setAttribute('datetime', j.updated);
      var age = Math.floor((Date.now() - Date.parse(j.updated)) / 864e5);
      if (age > STALE_AFTER_DAYS) {
        $('stale').hidden = false;
        $('stale').textContent = 'Berumur ' + age + ' hari. Mungkin tidak terbaru.';
      } else $('stale').hidden = true;

      var sel = $('commodity');
      sel.innerHTML = j.commodities.map(function (c) {
        return '<option value="' + esc(c.id) + '">' + esc(c.name) + (c.paired ? '' : ' (tanpa pembanding produsen)') + '</option>';
      }).join('');
      sel.disabled = false;
      var h = (location.hash || '').slice(1).split('/');
      var first = j.commodities.filter(function (c) { return c.paired; })[0] || j.commodities[0];
      var start = j.commodities.some(function (c) { return c.id === h[0]; }) ? h[0] : first.id;
      sel.value = start;
      show(start, h[1]);
    }).catch(function (e) {
      $('commodity').innerHTML = '<option>Tidak tersedia</option>';
      $('view').innerHTML = '';
      setAlert('Data tidak dapat dimuat.',
        'Berkas data tidak bisa diambil (' + e.message + '). Grafik dan tabel tidak ditampilkan agar tidak menyesatkan. ' +
        'Data lengkap tetap bisa diunduh lewat tautan di bagian bawah halaman.', loadIndex);
    });
  }
  $('commodity').addEventListener('change', function (e) { show(e.target.value); });

  /* ---- one commodity ------------------------------------------------ */
  function setHash() {
    if (!cur) return;
    history.replaceState(null, '', location.pathname + location.search + '#' + cur.c.id + (cur.sel ? '/' + cur.sel : ''));
  }

  function show(id, selId) {
    var my = ++token;
    destroyCharts();
    var c = index.commodities.filter(function (x) { return x.id === id; })[0];
    cur = { c: c, sp: null, sel: null, sort: { key: 'change', dir: -1, given: true } };
    setHash();
    setAlert(null);
    if (!c.paired) {
      $('view').innerHTML = '<section class="hero"><h2>' + esc(c.name) + '</h2>' +
        '<p class="empty">Tidak ada pembanding produsen untuk komoditas ini. Harga produsen tidak disurvei, jadi tidak ada selisih yang bisa dihitung.</p></section>';
      announce(c.name + ': tidak ada pembanding produsen.');
      return;
    }
    $('view').innerHTML = '<p class="empty">Memuat ' + esc(c.name) + '…</p>';
    announce('Memuat ' + c.name + '.');
    var p = cache[id] ? Promise.resolve(cache[id]) : getJSON('spread_' + id + '.json').then(function (j) {
      if (!j || !Array.isArray(j.national) || !Array.isArray(j.provinces) || !j.province_series) throw new Error('spread_' + id + '.json: bentuk tidak dikenal');
      return (cache[id] = j);
    });
    p.then(function (sp) {
      if (my !== token) return;  // user already moved on
      cur.sp = sp;
      var ids = sp.provinces.map(function (r) { return r.region_id; });
      if (selId && ids.indexOf(selId) >= 0) cur.sel = selId;
      else if (!narrow() && ids.length) cur.sel = ids[0];
      render();
    }).catch(function (e) {
      if (my !== token) return;
      $('view').innerHTML = '';
      setAlert('Data tidak dapat dimuat.',
        'Data untuk ' + c.name + ' tidak bisa diambil (' + e.message + '). Tidak ada grafik yang ditampilkan. Data lengkap bisa diunduh di bagian bawah halaman.',
        function () { show(id, selId); });
    });
  }

  /* last row where both retail and producer exist */
  function lastBoth(rows, a, b) {
    for (var i = rows.length - 1; i >= 0; i--) if (rows[i][a] != null && rows[i][b] != null) return i;
    return -1;
  }

  function render() {
    var c = cur.c, sp = cur.sp, nat = sp.national, unit = c.denomination || 'kg';
    var li = lastBoth(nat, 1, 2), last = li >= 0 ? nat[li] : null;
    var html = '';
    // One short line for screen readers: the headline figure, never the whole view.
    var said = !last ? c.name + ': belum ada data eceran dan produsen sekaligus.'
      : last[1] >= last[2] ? c.name + ': pembeli membayar ' + nf1.format((last[1] / last[2] - 1) * 100) + '% lebih mahal daripada harga produsen.'
      : c.name + ': harga eceran nasional tercatat di bawah harga produsen.';

    /* hero */
    html += '<section class="hero rise" aria-labelledby="h-hero"><h2 id="h-hero">' + esc(c.name) + '</h2>';
    if (!last) {
      html += '<p class="empty">Belum ada hari dengan harga eceran dan produsen sekaligus.</p></section>';
    } else {
      var r = last[1], p = last[2], max = Math.max(r, p), gap = r - p, pct = (r / p - 1) * 100;
      html += '<p class="asof">Harga nasional per ' + esc(unit) + ', ' + esc(dfDate.format(dt(last[0]))) + '</p>';
      if (gap >= 0) {
        html += '<p class="headline">Pembeli membayar <b>' + nf1.format(pct) + '% lebih mahal</b> daripada harga yang diterima produsen.</p>';
      } else {
        html += '<p class="headline">Harga eceran nasional tercatat <b>di bawah</b> harga produsen. Ini bukan margin negatif; kemungkinan survei produsen tidak mewakili.</p>';
      }
      html += '<div class="ladder">' +
        '<div class="rung"><div class="rung-label"><span>Harga produsen</span><b>' + rp(p) + '</b></div>' +
        '<div class="bar" aria-hidden="true"><i class="p" style="width:' + (p / max * 100) + '%"></i></div></div>' +
        '<div class="rung"><div class="rung-label"><span>Harga eceran</span><b>' + rp(r) + '</b></div>' +
        '<div class="bar" aria-hidden="true">' +
        (gap >= 0
          ? '<i class="p base" style="width:' + (p / max * 100) + '%"></i><i class="g" style="width:' + (gap / max * 100) + '%"></i>'
          : '<i class="r" style="width:' + (r / max * 100) + '%"></i>') +
        '</div>' +
        (gap >= 0 ? '<p class="gap-note">Selisih ' + rp(gap) + ' per ' + esc(unit) + ' (bagian oranye).</p>' : '') +
        '</div></div>';
      var facts = '<b>Rasio eceran ÷ produsen:</b> ' + ratio(r / p);
      var target = secs(last[0]) - 28 * 864e5, old = null;
      for (var i = li; i >= 0; i--) if (nat[i][1] != null && nat[i][2] != null && secs(nat[i][0]) <= target) { old = nat[i]; break; }
      if (old) facts += ' <span>(4 minggu lalu ' + ratio(old[1] / old[2]) + ')</span>';
      var f2 = '<div class="facts"><span>' + facts + '</span>';
      if (last[3] != null) f2 += '<span><b>Pasar modern:</b> ' + rp(last[3]) + '</span>';
      if (last[4] != null) f2 += '<span><b>Pedagang besar:</b> ' + rp(last[4]) + '</span>';
      html += f2 + '</div></section>';
    }

    /* national chart */
    html += '<section class="block rise" style="--i:1" aria-labelledby="h-nat"><h2 id="h-nat">Harga nasional dari waktu ke waktu</h2>' +
      '<p class="sub">Eceran dan produsen ditampilkan utama. Pasar modern dan pedagang besar bisa dinyalakan dari legenda.</p>' +
      '<div class="chart-card"><div id="chart-nat"></div></div>' +
      '<p class="note">Titik menandai hari pasar yang punya data. PIHPS hanya mencatat pada hari kerja pasar, jadi akhir pekan dan hari libur memang kosong. Garis putus bila jedanya lebih dari ' + GAP_DAYS + ' hari.</p>' +
      '<details class="data" id="nat-details"><summary>Tampilkan sebagai tabel</summary><div class="tablewrap" id="nat-table"></div></details></section>';

    /* provinces */
    var invN = sp.provinces.filter(function (x) { return x.inverted; }).length;
    html += '<section class="block rise" style="--i:2" aria-labelledby="h-prov"><h2 id="h-prov">Perbandingan antarprovinsi</h2>' +
      '<p class="key">Rasio <b>1,75×</b> berarti pembeli membayar 75% lebih mahal daripada harga produsen. <b>Perubahan 4 minggu</b> adalah pergeseran rasio itu; angka naik (▲) berarti jarak harga produsen–toko melebar.</p>' +
      (invN ? '<p class="inv-note" id="inv-note"><span class="badge">Tidak representatif</span><span>' + invN + ' provinsi di bawah ini punya harga eceran lebih rendah daripada harga produsen. Itu bukan margin negatif: harga produsen hanya disurvei di daerah yang benar-benar memproduksi komoditas ini, jadi angkanya tidak mewakili provinsi tersebut. Tetap ditampilkan, tetapi jangan dibaca sebagai selisih sebenarnya.</span></p>' : '') +
      '<div class="prov-grid"><div class="tcol"><div id="prov-table"></div></div><div id="prov-panel"></div></div></section>';

    $('view').innerHTML = html;
    mountNationalTable();
    buildProvTable();
    renderPanel(false);
    mountCharts();
    announce(said);
  }

  /* ---- national data table (built on demand) ------------------------ */
  function mountNationalTable() {
    var d = $('nat-details');
    d.addEventListener('toggle', function () {
      if (!d.open || $('nat-table').firstChild) return;
      var rows = cur.sp.national.slice().reverse().map(function (r) {
        return '<tr><td>' + esc(r[0]) + '</td><td>' + rp(r[1]) + '</td><td>' + rp(r[2]) + '</td><td>' + rp(r[3]) + '</td><td>' + rp(r[4]) + '</td></tr>';
      }).join('');
      $('nat-table').innerHTML = '<table class="mini"><caption class="sr">Harga nasional per hari, terbaru di atas. Tanda – berarti tidak ada data.</caption>' +
        '<thead><tr><th scope="col">Tanggal</th><th scope="col">Eceran</th><th scope="col">Produsen</th><th scope="col">Pasar modern</th><th scope="col">Pedagang besar</th></tr></thead><tbody>' + rows + '</tbody></table>';
    });
  }

  /* ---- province table ----------------------------------------------- */
  var COLS = [
    { key: 'name', label: 'Provinsi', first: true, def: 1 },
    { key: 'over', label: 'Eceran ÷ produsen', def: -1 },
    { key: 'change', label: 'Perubahan 4 minggu', def: -1 }
  ];
  function val(r, k) { return k === 'name' ? r.name : k === 'over' ? r.latest_over : r.change_4w; }

  function buildProvTable() {
    var sp = cur.sp;
    var h = '<table class="prov"><caption class="sr">Provinsi: rasio harga eceran terhadap harga produsen dan perubahannya dalam 4 minggu. Urutan bisa diubah dengan tombol di judul kolom. Pilih nama provinsi untuk melihat grafiknya.</caption><thead><tr>';
    COLS.forEach(function (c) {
      h += '<th scope="col" data-k="' + c.key + '"><button type="button">' + esc(c.label) + '<span class="arrow" aria-hidden="true"></span></button></th>';
    });
    h += '</tr></thead><tbody id="prov-body"></tbody></table>';
    $('prov-table').innerHTML = h;
    $('prov-table').querySelector('thead').addEventListener('click', function (e) {
      var th = e.target.closest('th'); if (!th) return;
      var k = th.dataset.k, s = cur.sort, col = COLS.filter(function (c) { return c.key === k; })[0];
      if (!s.given && s.key === k) s.dir = -s.dir; else { s.key = k; s.dir = col.def; }
      s.given = false;
      fillProvBody();
    });
    $('prov-body').addEventListener('click', function (e) {
      var tr = e.target.closest('tr'); if (tr) select(tr.dataset.id, e.target.closest('button') !== null);
    });
    fillProvBody();
  }

  function fillProvBody() {
    var s = cur.sort, rows = cur.sp.provinces.slice();
    if (!s.given) {
      rows.sort(function (a, b) {
        var x = val(a, s.key), y = val(b, s.key);
        if (x == null && y == null) return 0;
        if (x == null) return 1;   // missing values always last
        if (y == null) return -1;
        return (typeof x === 'string' ? x.localeCompare(y, 'id') : x - y) * s.dir;
      });
    }
    // header state: the given order is change_4w descending
    document.querySelectorAll('#prov-table thead th').forEach(function (th) {
      var on = th.dataset.k === s.key;
      if (on) th.setAttribute('aria-sort', s.dir > 0 ? 'ascending' : 'descending'); else th.removeAttribute('aria-sort');
    });
    $('prov-body').innerHTML = rows.map(function (r) {
      var inv = !!r.inverted, ch = r.change_4w, chc, cht;
      if (ch == null) { chc = 'na'; cht = '–<span class="sr"> tidak ada data</span>'; }
      else if (Math.abs(ch) < 0.005) { chc = 'na'; cht = nf2.format(0) + '<span class="sr"> hampir tidak berubah</span>'; }
      else if (ch > 0) { chc = 'up'; cht = '<span aria-hidden="true">▲</span> ' + signed(ch, nf2) + '<span class="sr"> jarak melebar</span>'; }
      else if (ch < 0) { chc = 'dn'; cht = '<span aria-hidden="true">▼</span> ' + signed(ch, nf2) + '<span class="sr"> jarak menyempit</span>'; }
      else { chc = 'na'; cht = nf2.format(0); }
      var ov = r.latest_over;
      return '<tr data-id="' + esc(r.region_id) + '"' + (inv ? ' class="inv"' : '') + (r.region_id === cur.sel ? ' aria-selected="true"' : '') + '>' +
        '<th scope="row"><button type="button" class="rowbtn"' + (r.region_id === cur.sel ? ' aria-current="true"' : '') + '>' + esc(r.name) + '</button>' +
        (inv ? '<span class="badge" title="Harga eceran di bawah harga produsen; survei produsen tidak mewakili provinsi ini.">Tidak representatif</span>' : '') + '</th>' +
        '<td class="ratio' + (ov == null ? ' na' : '') + '">' + (ov == null ? '–<span class="sr"> tidak ada data</span>' :
          '<b>' + ratio(ov) + '</b>' + (inv ? '' : '<small>' + signed((ov - 1) * 100, nf0) + '%</small>')) + '</td>' +
        '<td class="chg ' + chc + '">' + cht + '</td></tr>';
    }).join('');
    markSelected();
  }

  function markSelected() {
    document.querySelectorAll('#prov-body tr').forEach(function (tr) {
      var on = tr.dataset.id === cur.sel;
      tr.classList.toggle('sel', on);
      var b = tr.querySelector('.rowbtn');
      if (on) b.setAttribute('aria-current', 'true'); else b.removeAttribute('aria-current');
    });
  }

  function select(id, viaButton) {
    if (id === cur.sel) { if (narrow()) panelIntoView(); return; }
    cur.sel = id;
    setHash();
    markSelected();
    renderPanel(true);
    mountProvChart();
    if (narrow()) panelIntoView();
  }
  function panelIntoView() {
    var h = $('h-pp');
    if (!h) return;
    h.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' });
    h.focus({ preventScroll: true });
  }

  /* ---- province panel ----------------------------------------------- */
  function renderPanel(userPicked) {
    var box = $('prov-panel'), sp = cur.sp;
    var r = sp.provinces.filter(function (x) { return x.region_id === cur.sel; })[0];
    if (!r) {
      box.innerHTML = '<div class="prov-panel empty-panel"><p class="empty">Pilih provinsi di tabel untuk melihat grafik harganya.</p></div>';
      return;
    }
    var ser = sp.province_series[r.region_id] || [], li = lastBoth(ser, 1, 2), l = li >= 0 ? ser[li] : null;
    var ch = r.change_4w;
    box.innerHTML = '<section class="prov-panel" aria-labelledby="h-pp">' +
      '<button type="button" class="btn ghost back" id="back">← Kembali ke tabel</button>' +
      '<h3 id="h-pp" tabindex="-1">' + esc(r.name) + '</h3>' +
      '<p class="metrics"><span>Rasio <b>' + ratio(r.latest_over) + '</b></span>' +
      '<span>Perubahan 4 minggu <b>' + (ch == null ? '–' : signed(ch, nf2)) + '</b></span>' +
      (l ? '<span>Terakhir ' + esc(dfDay.format(dt(l[0]))) + ': eceran <b>' + rp(l[1]) + '</b>, produsen <b>' + rp(l[2]) + '</b></span>' : '') + '</p>' +
      (r.inverted ? '<p class="inv-note"><span class="badge">Tidak representatif</span><span>Harga eceran di sini tercatat lebih rendah daripada harga produsen. Survei produsen tidak mewakili provinsi ini, jadi grafik di bawah jangan dibaca sebagai selisih sebenarnya.</span></p>' : '') +
      (ser.length ? '<div class="chart-card"><div id="chart-prov"></div></div>' +
        '<details class="data" id="prov-details"><summary>Tampilkan sebagai tabel</summary><div class="tablewrap" id="prov-tbl"></div></details>'
        : '<p class="empty">Tidak ada riwayat harga untuk provinsi ini.</p>') +
      '</section>';
    $('back').addEventListener('click', function () {
      var b = document.querySelector('#prov-body tr.sel .rowbtn');
      if (b) { b.scrollIntoView({ block: 'center' }); b.focus({ preventScroll: true }); }
    });
    var d = $('prov-details');
    if (d) d.addEventListener('toggle', function () {
      if (!d.open || $('prov-tbl').firstChild) return;
      var rows = ser.slice().reverse().map(function (x) {
        return '<tr><td>' + esc(x[0]) + '</td><td>' + rp(x[1]) + '</td><td>' + rp(x[2]) + '</td></tr>';
      }).join('');
      $('prov-tbl').innerHTML = '<table class="mini"><caption class="sr">Harga ' + esc(r.name) + ' per hari, terbaru di atas.</caption><thead><tr><th scope="col">Tanggal</th><th scope="col">Eceran</th><th scope="col">Produsen</th></tr></thead><tbody>' + rows + '</tbody></table>';
    });
    // Only a row the user picked earns its own announcement; on a fresh commodity load the
    // headline line from render() is the one thing worth saying, and this would overwrite it.
    if (userPicked) announce('Menampilkan grafik ' + r.name + '.');
  }

  /* ---- charts ------------------------------------------------------- */
  function destroyCharts() {
    if (cur && cur.charts) cur.charts.forEach(function (c) { c.destroy(); });
    if (cur) cur.charts = [];
  }
  function mountCharts() {
    destroyCharts();
    mountNatChart();
    mountProvChart();
  }
  function track(name, ch) {
    cur.charts = (cur.charts || []).filter(function (c) { if (c.name === name) { c.destroy(); return false; } return true; });
    ch.name = name; cur.charts.push(ch);
  }
  function mountNatChart() {
    var host = $('chart-nat'); if (!host) return;
    var rows = cur.sp.national;
    track('nat', makeChart(host, {
      rows: rows, ratio: true, ranges: true, vis: vis, unit: cur.c.denomination || 'kg',
      title: cur.c.name,
      series: [
        { i: 1, label: 'Eceran', cls: 'retail', w: 2.5 },
        { i: 2, label: 'Produsen', cls: 'producer', w: 2.5 },
        { i: 3, label: 'Pasar modern', cls: 'modern', w: 1.5, dash: [6, 4], key: 'modern' },
        { i: 4, label: 'Pedagang besar', cls: 'wholesale', w: 1.5, dash: [2, 3], key: 'wholesale' }
      ]
    }));
  }
  function mountProvChart() {
    var host = $('chart-prov'); if (!host) return;
    var r = cur.sp.provinces.filter(function (x) { return x.region_id === cur.sel; })[0];
    var ser = cur.sp.province_series[cur.sel] || [];
    track('prov', makeChart(host, {
      rows: ser, ratio: true, unit: cur.c.denomination || 'kg', title: r ? r.name : '',
      vis: {},
      series: [
        { i: 1, label: 'Eceran', cls: 'retail', w: 2.5 },
        { i: 2, label: 'Produsen', cls: 'producer', w: 2.5 }
      ]
    }));
  }

  /* Build legend + readout + uPlot into host. rows: [[date, v1, v2, ...]] ascending. */
  function makeChart(host, cfg) {
    var rows = cfg.rows, S = cfg.series, nS = S.length;
    var ink = cssVar('--ink'), grid = cssVar('--line'), surface = cssVar('--surface'), sans = cssVar('--sans');

    // x values; insert an all-null point inside any long calendar gap so the line breaks there
    var xs = [], ys = S.map(function () { return []; }), syn = [], real = [];
    rows.forEach(function (r, k) {
      var x = secs(r[0]);
      if (k && x - xs[xs.length - 1] > GAP_DAYS * 86400) {
        xs.push(xs[xs.length - 1] + 86400); syn.push(true); real.push(-1);
        ys.forEach(function (a) { a.push(null); });
      }
      xs.push(x); syn.push(false); real.push(k);
      S.forEach(function (s, j) { ys[j].push(r[s.i] == null ? null : r[s.i]); });
    });
    var dense = xs.length > 120;
    var has = S.map(function (s, j) { return ys[j].some(function (v) { return v != null; }); });
    S.forEach(function (s) {
      s.color = cssVar('--' + s.cls);
      s.on = s.key ? !!cfg.vis[s.key] : true;
    });

    host.innerHTML = '';
    var legend = document.createElement('div'); legend.className = 'controls';
    var plot = document.createElement('div'); plot.className = 'chart';
    var span = rows.length ? dfDate.format(dt(rows[0][0])) + ' sampai ' + dfDate.format(dt(rows[rows.length - 1][0])) : '';
    plot.setAttribute('role', 'img');
    plot.setAttribute('aria-label', 'Grafik garis harga ' + cfg.title + ' per ' + cfg.unit + ', ' + span + ': ' +
      S.filter(function (s, j) { return has[j]; }).map(function (s) { return s.label.toLowerCase(); }).join(', ') +
      '. Nilai lengkap ada di tabel di bawah grafik.');
    host.appendChild(legend); host.appendChild(plot);

    var html = '<span class="readdate muted" data-date></span>';
    S.forEach(function (s, j) {
      html += '<label class="check"><input type="checkbox" data-j="' + j + '"' + (s.on && has[j] ? ' checked' : '') + (has[j] ? '' : ' disabled') + '>' +
        '<span><i class="sw ' + s.cls + '"></i>' + esc(s.label) + (has[j] ? '' : ' (tidak ada data)') + ' <b data-v="' + j + '"></b></span></label>';
    });
    if (cfg.ratio) html += '<span class="muted">Rasio <b data-r></b></span>';
    var spanDays = xs.length ? (xs[xs.length - 1] - xs[0]) / 86400 : 0;
    var ranges = cfg.ranges ? [[90, '3 bulan'], [365, '1 tahun']].filter(function (r) { return spanDays > r[0] * 1.15; }) : [];
    if (ranges.length) {
      html += '<span class="seg" role="group" aria-label="Rentang waktu">' +
        ranges.map(function (r) { return '<button type="button" data-days="' + r[0] + '" aria-pressed="false">' + r[1] + '</button>'; }).join('') +
        '<button type="button" data-days="0" aria-pressed="true">Semua</button></span>';
    }
    legend.innerHTML = html;

    function readout(idx) {
      var k = idx == null ? -1 : idx;
      if (k < 0) { for (var q = xs.length - 1; q >= 0; q--) if (!syn[q]) { k = q; break; } }
      var d = legend.querySelector('[data-date]');
      if (k < 0) { d.textContent = 'Tidak ada data'; return; }
      var gap = syn[k];
      d.textContent = gap ? 'Jeda data' : dfLong.format(new Date(xs[k] * 1000));
      S.forEach(function (s, j) { legend.querySelector('[data-v="' + j + '"]').textContent = gap ? '–' : rp(ys[j][k]); });
      var rr = legend.querySelector('[data-r]');
      if (rr) rr.textContent = gap || ys[0][k] == null || ys[1][k] == null ? '–' : ratio(ys[0][k] / ys[1][k]);
    }

    function size() {
      // Measure the host, for the same reason the observer watches it: `plot.clientWidth` is
      // inflated by an oversized canvas, so it can never report a width smaller than the chart.
      var w = host.clientWidth || plot.clientWidth || 320;
      return { width: w, height: w < 520 ? 250 : 340 };
    }
    var sz = size();
    var u = new uPlot({
      width: sz.width, height: sz.height,
      padding: [10, 18, 0, 0],
      legend: { show: false },
      cursor: { drag: { x: false, y: false, setScale: false }, y: false, points: { size: 9 } },
      scales: { x: { time: true } },
      tzDate: function (t) { return uPlot.tzDate(new Date(t * 1e3), 'Etc/UTC'); },
      series: [{}].concat(S.map(function (s, j) {
        return {
          label: s.label, stroke: s.color, width: s.w, dash: s.dash, spanGaps: false,
          show: s.on && has[j],
          points: { show: true, size: dense ? 3 : 6, width: dense ? 0 : 1.5, stroke: s.color, fill: dense ? s.color : surface }
        };
      })),
      bands: [{ series: [1, 2], fill: rgba(S[0].color, 0.13) }],
      axes: [
        { stroke: ink, font: '12px ' + sans, grid: { stroke: grid, width: 1 }, ticks: { stroke: grid, width: 1 },
          values: function (uu, sp) {
            var d = (xs[xs.length - 1] - xs[0]) / 86400;
            var f = d > 900 ? dfYear : d > 70 ? dfMon : dfDay;
            return sp.map(function (v) { return f.format(new Date(v * 1000)); });
          } },
        { stroke: ink, font: '12px ' + sans, grid: { stroke: grid, width: 1 }, ticks: { stroke: grid, width: 1 },
          values: function (uu, sp) { return sp.map(function (v) { return nf0.format(v); }); },
          size: function (uu, vals) { return vals ? Math.max.apply(null, vals.map(function (s) { return String(s).length; })) * 7 + 18 : 56; } }
      ],
      hooks: { setCursor: [function (uu) { readout(uu.cursor.idx); }] }
    }, [xs].concat(ys), plot);
    readout(null);

    legend.addEventListener('change', function (e) {
      var j = e.target.dataset.j; if (j == null) return;
      var s = S[j]; if (s.key) cfg.vis[s.key] = e.target.checked;
      u.setSeries(+j + 1, { show: e.target.checked });
    });
    legend.addEventListener('click', function (e) {
      var b = e.target.closest('button[data-days]'); if (!b) return;
      var days = +b.dataset.days;
      legend.querySelectorAll('button[data-days]').forEach(function (x) { x.setAttribute('aria-pressed', String(x === b)); });
      var max = xs[xs.length - 1];
      u.setScale('x', days ? { min: Math.max(xs[0], max - days * 86400), max: max } : { min: xs[0], max: max });
    });

    // Observe the host, not `plot`: an oversized canvas props `plot` open at its own width, so
    // shrinking the viewport never changes it and the chart stays too wide (320px phone: 350px page).
    // The host is laid out by the page, so it always reports the width actually available.
    var ro = typeof ResizeObserver === 'function' ? new ResizeObserver(function () {
      var s2 = size(); if (s2.width !== u.width || s2.height !== u.height) u.setSize(s2);
    }) : null;
    if (ro) ro.observe(host);

    return { destroy: function () { if (ro) ro.disconnect(); u.destroy(); } };
  }

  /* status line for screen readers: the only live region on the page */
  var live = document.createElement('div');
  live.id = 'sr-status'; live.className = 'sr'; live.setAttribute('role', 'status');
  document.body.appendChild(live);
  function announce(text) {
    // Clear first so repeating the same sentence (re-picking a commodity) is announced again.
    live.textContent = '';
    setTimeout(function () { live.textContent = text; }, 50);
  }

  loadIndex();
})();
