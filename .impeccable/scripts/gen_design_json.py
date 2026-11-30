"""Generate .impeccable/design.json from DESIGN.md's tokens. Run from the repo root."""
import colorsys
import datetime
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
DESIGN = (ROOT / "DESIGN.md").read_text(encoding="utf-8")


def hx(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def ramp(h):
    r, g, b = hx(h)
    hh, _, s = colorsys.rgb_to_hls(r, g, b)
    out = []
    for lum in (.15, .25, .35, .45, .58, .70, .82, .95):
        sat = max(0.0, min(1.0, s * (1 - abs(lum - .5) * 1.2)))
        rr, gg, bb = colorsys.hls_to_rgb(hh, lum, sat)
        out.append("#%02x%02x%02x" % (round(rr * 255), round(gg * 255), round(bb * 255)))
    return out


ROLE = {
    "retail-rust": "primary", "producer-teal": "primary", "narrowing": "primary",
    "night-retail": "primary", "night-producer": "primary",
    "modern-violet": "secondary", "wholesale-ochre": "secondary",
    "night-modern": "secondary", "night-wholesale": "secondary",
    "focus-blue": "tertiary", "caution-wash": "tertiary", "caution-ink": "tertiary",
    "caution-rule": "tertiary", "widening": "tertiary", "night-focus": "tertiary",
    "night-caution-wash": "tertiary", "night-caution-ink": "tertiary",
    "night-caution-rule": "tertiary", "night-widening": "tertiary",
}

front = DESIGN.split("---", 2)[1]
colors_block = front.split("colors:", 1)[1].split("typography:", 1)[0]
colors = dict(re.findall(r'^\s+([a-z-]+):\s*"(#[0-9a-f]{6})"', colors_block, re.M))


def title(slug):
    return " ".join(w.capitalize() for w in slug.split("-"))


color_meta = {
    k: {"role": ROLE.get(k, "neutral"), "displayName": title(k), "canonical": v, "tonalRamp": ramp(v)}
    for k, v in colors.items()
}


def section(name):
    m = re.search(r"^## " + re.escape(name) + r"\n(.*?)(?=^## |\Z)", DESIGN, re.M | re.S)
    return m.group(1) if m else ""


rules = []
SEC = {"Colors": "colors", "Typography": "typography", "Layout": "layout", "Elevation & Depth": "elevation"}
for sec_name, tag in SEC.items():
    for n, b in re.findall(r"\*\*(The [^*]+? Rule)\.\*\* (.+)", section(sec_name)):
        rules.append({"name": n, "body": b.strip(), "section": tag})

overview = section("Overview")
north = re.search(r'Creative North Star: "([^"]+)"', overview).group(1)
paras = [p.strip() for p in overview.split("\n\n") if p.strip() and not p.lstrip().startswith(("**Creative", "**Key", "- "))]
key_chars = [l[2:].strip() for l in overview.split("**Key Characteristics:**", 1)[1].splitlines() if l.startswith("- ")]

dd = section("Do's and Don'ts")
dos = [re.sub(r"\*\*(Do)\*\*", r"\1", l[2:]).strip() for l in dd.split("### Don't:")[0].splitlines() if l.startswith("- ")]
donts = [re.sub(r"\*\*(Don't)\*\*", r"\1", l[2:]).strip() for l in dd.split("### Don't:")[1].splitlines() if l.startswith("- ")]

BTN = (".ds-btn{font:inherit;font-size:.875rem;cursor:pointer;padding:8px 14px;min-height:40px;"
       "border:1px solid var(--ink,#14211b);background:var(--surface,#f7fbf8);color:var(--ink,#14211b);border-radius:0}"
       ".ds-btn:hover{background:var(--sel,#d9e7de)}"
       ".ds-btn:focus-visible{outline:3px solid var(--focus,#1b4fd8);outline-offset:2px;border-radius:2px}")
BADGE = (".ds-badge{display:inline-block;font-size:.75rem;font-weight:700;letter-spacing:.04em;text-transform:uppercase;"
         "color:var(--warn-ink,#5a3a00);background:var(--warn-bg,#fff1b8);border:1px dashed var(--warn-line,#a06800);"
         "padding:0 6px;line-height:1.5}")

components = [
    {"name": "Button", "kind": "button", "refersTo": "button",
     "description": "Square ruled control. Hover tints to selection; focus is a 3px blue ring.",
     "html": '<button class="ds-btn" type="button">Mode terang</button>', "css": BTN},
    {"name": "Button, pressed", "kind": "button", "refersTo": "button-pressed",
     "description": "Toggled state: inverts to an ink fill. Used by the theme switch and segmented controls.",
     "html": '<button class="ds-btn ds-on" type="button" aria-pressed="true">1 tahun</button>',
     "css": BTN + ".ds-on{background:var(--ink,#14211b);color:var(--bg,#e9f1ec)}"},
    {"name": "Commodity picker", "kind": "input", "refersTo": "select-commodity",
     "description": "The page's primary control: a native select with a 2px ink border and a tracked uppercase label.",
     "html": '<label class="ds-pick"><span>Komoditas</span><select class="ds-select">'
             "<option>Beras Kualitas Bawah I</option><option>Cabai Rawit Merah</option></select></label>",
     "css": ".ds-pick{display:flex;flex-wrap:wrap;align-items:center;gap:8px 14px}"
            ".ds-pick span{font-size:.75rem;letter-spacing:.12em;text-transform:uppercase;font-weight:600;color:var(--muted,#47564d)}"
            ".ds-select{font:inherit;font-size:1.05rem;min-height:46px;padding:8px 12px;border:2px solid var(--ink,#14211b);"
            "background:var(--surface,#f7fbf8);color:var(--ink,#14211b);border-radius:0;max-width:26rem;width:100%}"
            ".ds-select:focus-visible{outline:3px solid var(--focus,#1b4fd8);outline-offset:2px}"},
    {"name": "Price ladder", "kind": "custom", "refersTo": "card-hero",
     "description": "Signature: producer and retail on one scale, the gap drawn as its own rust segment.",
     "html": '<div class="ds-ladder"><p class="ds-lede">Pembeli membayar <b>14,8% lebih mahal</b> daripada harga yang diterima produsen.</p>'
             '<div class="ds-rung"><div class="ds-rl"><span>Harga produsen</span><b>Rp 13.150</b></div>'
             '<div class="ds-bar"><i class="ds-p" style="width:87%"></i></div></div>'
             '<div class="ds-rung"><div class="ds-rl"><span>Harga eceran</span><b>Rp 15.100</b></div>'
             '<div class="ds-bar"><i class="ds-p" style="width:87%"></i><i class="ds-g" style="width:13%"></i></div></div></div>',
     "css": ".ds-ladder{background:var(--surface,#f7fbf8);border:1px solid var(--line,#b4c7bb);border-top:4px solid var(--ink,#14211b);"
            "padding:20px 24px;display:grid;gap:14px;font-variant-numeric:tabular-nums}"
            ".ds-lede{font:400 1.35rem/1.35 'Iowan Old Style','Palatino Linotype',Georgia,serif;margin:0 0 6px;color:var(--ink,#14211b)}"
            ".ds-lede b{font-weight:700;color:var(--retail,#b93a14)}.ds-rung{display:grid;gap:4px}"
            ".ds-rl{display:flex;justify-content:space-between;font-size:.95rem;color:var(--ink,#14211b)}.ds-rl b{font-size:1.15rem}"
            ".ds-bar{height:28px;display:flex}.ds-bar i{display:block;height:100%}"
            ".ds-p{background:var(--producer,#0b6b5d)}.ds-g{background:var(--retail,#b93a14)}"},
    {"name": "Unrepresentative badge", "kind": "chip", "refersTo": "badge-unrepresentative",
     "description": "Signature caveat marker: caution colours with a dashed border, so it reads as a warning, not a highlight.",
     "html": '<span class="ds-badge">Tidak representatif</span>', "css": BADGE},
    {"name": "Province rows, with an inverted row", "kind": "custom", "refersTo": "badge-unrepresentative",
     "description": "A normal row beside one whose producer price is not representative: hatched, italic graphite ratio, badge under the name.",
     "html": '<table class="ds-prov"><tbody>'
             '<tr><th scope="row">Jambi</th><td><b>1,67×</b><small>+67%</small></td><td class="ds-up">▲ +0,03</td></tr>'
             '<tr class="ds-inv"><th scope="row">Papua Barat<br><span class="ds-badge">Tidak representatif</span></th>'
             '<td class="ds-r"><b>0,88×</b></td><td>0,00</td></tr></tbody></table>',
     "css": ".ds-prov{width:100%;border-collapse:collapse;background:var(--surface,#f7fbf8);border:1px solid var(--line,#b4c7bb);font-variant-numeric:tabular-nums}"
            ".ds-prov th,.ds-prov td{padding:8px 10px;border-bottom:1px solid var(--line,#b4c7bb);text-align:right;color:var(--ink,#14211b)}"
            ".ds-prov th{text-align:left;font-weight:600}.ds-prov small{display:block;color:var(--muted,#47564d);font-size:.75rem}"
            ".ds-up{color:var(--bad,#a8320f);font-weight:700}"
            ".ds-inv th,.ds-inv td{background-image:repeating-linear-gradient(135deg,transparent 0 7px,"
            "color-mix(in srgb,var(--warn-line,#a06800) 22%,transparent) 7px 8px)}"
            ".ds-r{color:var(--muted,#47564d);font-style:italic}" + BADGE},
    {"name": "Load failure alert", "kind": "custom", "refersTo": "badge-unrepresentative",
     "description": "Shown instead of any chart when data cannot load. Never paired with stale data.",
     "html": '<div class="ds-alert" role="alert"><strong>Data tidak dapat dimuat.</strong>'
             "Berkas data tidak bisa diambil (index.json: HTTP 404). Grafik dan tabel tidak ditampilkan agar tidak menyesatkan.<br>"
             '<button class="ds-btn" type="button">Coba lagi</button></div>',
     "css": ".ds-alert{border:2px solid var(--warn-line,#a06800);background:var(--warn-bg,#fff1b8);color:var(--warn-ink,#5a3a00);padding:14px 16px}"
            ".ds-alert strong{display:block;font-size:1.1rem;margin-bottom:4px}.ds-alert .ds-btn{margin-top:10px}" + BTN},
    {"name": "Download link", "kind": "button", "refersTo": "download-link",
     "description": "Square ruled tile; inverts to ink on hover.",
     "html": '<a class="ds-dl" href="#">price.parquet</a>',
     "css": ".ds-dl{display:inline-block;padding:9px 12px;min-height:44px;border:1px solid var(--ink,#14211b);"
            "background:var(--surface,#f7fbf8);color:var(--ink,#14211b);text-decoration:none;font-size:.9rem}"
            ".ds-dl:hover{background:var(--ink,#14211b);color:var(--bg,#e9f1ec)}"
            ".ds-dl:focus-visible{outline:3px solid var(--focus,#1b4fd8);outline-offset:2px}"},
]

doc = {
    "schemaVersion": 2,
    "generatedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
    "title": "Design System: Harga Pangan",
    "extensions": {
        "colorMeta": color_meta,
        "typographyMeta": {
            "display": {"displayName": "Display", "purpose": "Masthead title only."},
            "headline": {"displayName": "Headline", "purpose": "The lede sentence that states the figure."},
            "title": {"displayName": "Title", "purpose": "Section heads and the hero commodity name."},
            "body": {"displayName": "Body", "purpose": "Everything read as data, with tabular figures."},
            "label": {"displayName": "Label", "purpose": "Uppercase tracked kickers and control labels."},
        },
        "shadows": [{"name": "selected-row-bar", "value": "inset 4px 0 0 var(--ink)",
                     "purpose": "The only shadow: a 4px ink bar on the selected province row, drawn inset so it takes no layout space. The system is otherwise flat."}],
        "motion": [{"name": "ease-entrance", "value": "cubic-bezier(0.2, 0.7, 0.2, 1)",
                    "purpose": "The single entrance: sections rise 8px over 0.5s with a 70ms stagger; ladder bars grow from the left over 0.7s. Nothing animates afterwards; none under prefers-reduced-motion."}],
        "breakpoints": [{"name": "phone-narrow", "value": "480px"}, {"name": "tablet", "value": "720px"},
                        {"name": "two-column", "value": "960px"}],
    },
    "components": components,
    "narrative": {"northStar": north, "overview": "\n\n".join(paras), "keyCharacteristics": key_chars,
                  "rules": rules, "dos": dos, "donts": donts},
}

out = ROOT / ".impeccable" / "design.json"
out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"colors={len(color_meta)} components={len(components)} rules={len(rules)} dos={len(dos)} donts={len(donts)} keychars={len(key_chars)}")
