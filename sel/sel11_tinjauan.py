# ═══════════════════════════════════════════════════════════════════════
#  SEL 11 — Tinjauan cepat HTML (opsional, untuk memeriksa hasil sendiri)
#
#  Bukan produk akhir — alat periksa: apakah genangan jatuh di tempat yang
#  masuk akal, apakah ia menempel di lembah sungai, apakah ada DAS yang
#  domainnya meleset. Memakai GEN (vektor dari Sel 10), jadi ringan dan
#  konsisten dengan shapefile.
#
#  Basemap (pilih satu, radio di panel kanan atas):
#    Citra Satelit — Esri World Imagery; bawaan, untuk melihat permukiman
#                    dan sawah yang tergenang
#    Topografi      — OpenTopoMap; sungai + kontur + bayangan relief, paling
#                    berguna untuk memeriksa apakah genangan ikut lembah
#    OpenStreetMap  — jalan dan nama tempat
#    Positron       — polos; paling mudah membaca warna status
#
#  Overlay (centang, bisa ditumpuk):
#    Sungai (Esri Hydro) — garis air transparan, tetap terbaca di atas citra
#    Alur model          — channel.geojson dari FastFlood: alur yang
#                    DIKELUARKAN dari statistik. Lihat TAMPIL_KANAL_MODEL.
# ═══════════════════════════════════════════════════════════════════════
import folium
from folium.plugins import Fullscreen, MiniMap

TAMPIL_KANAL_MODEL = False   # True = gambar alur sungai yang dipakai model.
                             # Paling informatif untuk memeriksa mengapa
                             # suatu kecamatan tidak tergenang, tapi 168 DAS
                             # alur OSM membuat HTML membengkak — nyalakan
                             # saat memeriksa, matikan untuk dibagikan.
MAKS_KANAL_DAS = 40          # batas jumlah DAS yang alurnya digambar
TOL_KANAL      = 0.0002      # penyederhanaan garis alur, derajat (±22 m)

assert "KEC_PETA" in globals(), "jalankan Sel 8 dulu"
assert "GEN" in globals(), "jalankan Sel 10 dulu"

MOD = KEC_PETA[KEC_PETA.dimodelkan].copy()
assert len(MOD), "tidak ada kecamatan dimodelkan"
b = MOD.total_bounds

# tiles=None: semua basemap ditambahkan eksplisit, yang pertama jadi bawaan
peta = folium.Map(location=[(b[1]+b[3])/2, (b[0]+b[2])/2], zoom_start=7,
                  tiles=None, control_scale=True)

BASEMAP = [
    ("Citra Satelit",
     "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/"
     "MapServer/tile/{z}/{y}/{x}",
     "Esri, Maxar, Earthstar Geographics", 19),
    ("Topografi (sungai + kontur)",
     "https://a.tile.opentopomap.org/{z}/{x}/{y}.png",
     "© OpenTopoMap (CC-BY-SA) · data © OpenStreetMap · SRTM", 17),
    ("OpenStreetMap",
     "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
     "© OpenStreetMap contributors", 19),
    ("Positron (polos)",
     "https://basemaps.cartocdn.com/light_all/{z}/{x}/{y}.png",
     "© OpenStreetMap contributors © CARTO", 20),
]
for nama, url, attr, zmaks in BASEMAP:
    folium.TileLayer(tiles=url, attr=attr, name=nama, overlay=False,
                     control=True, max_zoom=zmaks).add_to(peta)

# overlay sungai transparan — tetap terbaca di atas citra satelit
folium.TileLayer(
    tiles="https://server.arcgisonline.com/ArcGIS/rest/services/Reference/"
          "World_Hydro_Reference_Overlay/MapServer/tile/{z}/{y}/{x}",
    attr="Esri", name="Sungai (Esri Hydro)", overlay=True, control=True,
    show=True, max_zoom=19).add_to(peta)

# ── status kecamatan (lingkup pemodelan saja, bukan seluruh Indonesia) ──
#  fillOpacity ditahan 0.30 dan garis dipertegas agar citra satelit di
#  bawahnya tetap terlihat; naikkan kalau ingin warna status lebih tegas.
folium.GeoJson(
    MOD[["KEC_ID", KEC_NAMA, KEC_KAB, "status", "genangan_km2",
         "d_maks", "geometry"]].to_json(),
    name="Status kecamatan",
    style_function=lambda f: {"fillColor": WARNA.get(f["properties"]["status"],
                                                     WARNA_KOSONG),
                              "color": "#ffffff", "weight": 1.0,
                              "fillOpacity": 0.30},
    highlight_function=lambda f: {"weight": 3, "color": "#000"},
    tooltip=folium.GeoJsonTooltip(
        fields=[KEC_NAMA, KEC_KAB, "status", "genangan_km2", "d_maks"],
        aliases=["Kecamatan", "Kab/Kota", "Status", "Genangan (km²)", "D maks (m)"],
        localize=True),
).add_to(peta)

# ── batas DAS yang dimodelkan ──────────────────────────────────────────
if GEOM_DAS:
    _das = gpd.GeoDataFrame({"DAS": list(GEOM_DAS)},
                            geometry=list(GEOM_DAS.values()), crs=4326)
    folium.GeoJson(
        _das.to_json(), name="Batas DAS",
        style_function=lambda f: {"fill": False, "color": "#ffd400",
                                  "weight": 1.8},
        tooltip=folium.GeoJsonTooltip(fields=["DAS"], aliases=["DAS"]),
    ).add_to(peta)

# ── genangan per kelas kedalaman ───────────────────────────────────────
#  Warna hangat, bukan biru: di atas citra satelit biru tenggelam dengan
#  laut dan sungai. Urutan layer: dangkal dulu, dalam paling atas.
WARNA_GEN = {"DANGKAL": "#9ecae1", "SEDANG": "#2171b5", "DALAM": "#08306b"}
for kn, kl in sorted({(int(r.KELAS_N), str(r.KELAS)) for _, r in GEN.iterrows()}):
    sub = GEN[GEN.KELAS_N == kn]
    folium.GeoJson(
        sub[["KELAS", "DAS", "LUAS_KM2", "geometry"]].to_json(),
        name=f"Genangan {kl.lower()}",
        style_function=lambda f, c=WARNA_GEN.get(kl, "#f07f2e"): {
            "fillColor": c, "color": c, "weight": 0.3, "fillOpacity": 0.80},
        tooltip=folium.GeoJsonTooltip(fields=["KELAS", "DAS", "LUAS_KM2"],
                                      aliases=["Kelas", "DAS", "Luas (km²)"]),
    ).add_to(peta)

# ── alur sungai yang DIPAKAI MODEL (opsional) ──────────────────────────
#  Inilah alur yang dibuang dari statistik oleh topeng(). Kalau sebuah
#  kecamatan berstatus NORMAL padahal hujannya tinggi, lapisan ini sering
#  menjelaskannya: airnya terhitung berada di alur, bukan sebagai genangan.
_n_kanal = 0
if TAMPIL_KANAL_MODEL and "INFO_IDX" in globals():
    _bag_ch = []
    for nd, inf in INFO_IDX.head(MAKS_KANAL_DAS).iterrows():
        p_ch = f"{OUTDIR}/{inf['tag']}/channel.geojson"
        if not (isinstance(inf["tag"], str) and os.path.exists(p_ch)
                and os.path.getsize(p_ch) > 0):
            continue
        try:
            ch = baca_channel(p_ch)[0]   # [VM] pembaca per fitur (Sel 6), lihat B2
            ch = ch[ch.geometry.notna() & ~ch.geometry.is_empty]
            if len(ch):
                _bag_ch.append(gpd.GeoDataFrame(
                    {"DAS": nd}, geometry=ch.geometry.simplify(TOL_KANAL),
                    crs=4326))
        except Exception:
            pass
    if _bag_ch:
        CH = gpd.GeoDataFrame(pd.concat(_bag_ch, ignore_index=True), crs=4326)
        _n_kanal = len(CH)
        folium.GeoJson(
            CH.to_json(), name=f"Alur model ({_n_kanal:,} garis)",
            style_function=lambda f: {"color": "#29b6f6", "weight": 1.2,
                                      "opacity": 0.9},
            tooltip=folium.GeoJsonTooltip(fields=["DAS"], aliases=["DAS"]),
        ).add_to(peta)

folium.LayerControl(collapsed=False).add_to(peta)
Fullscreen().add_to(peta); MiniMap(toggle_display=True).add_to(peta)

# ── legenda ────────────────────────────────────────────────────────────
_lg_st = "".join(
    f"<div><span style='display:inline-block;width:13px;height:13px;"
    f"background:{WARNA[s]};border:1px solid #666;margin-right:6px'></span>{s}</div>"
    for s in ["AWAS", "SIAGA", "WASPADA", "NORMAL"])
_lg_gn = "".join(
    f"<div><span style='display:inline-block;width:13px;height:13px;"
    f"background:{WARNA_GEN[k]};border:1px solid #666;margin-right:6px'></span>{t}</div>"
    for k, t in [("DANGKAL", "5–20 cm"), ("SEDANG", "20–50 cm"), ("DALAM", "&gt;50 cm")])
peta.get_root().html.add_child(folium.Element(f"""
<div style="position:fixed;bottom:24px;left:24px;z-index:9999;background:#fff;
     padding:10px 14px;border:1px solid #888;border-radius:4px;
     font:12px sans-serif;line-height:1.5;max-width:230px">
  <b>Status kecamatan</b>{_lg_st}
  <div style="margin-top:8px"><b>Genangan</b>{_lg_gn}</div>
  <div style="margin-top:8px;color:#666;border-top:1px solid #ddd;padding-top:6px">
    {PERIODE_TEKS}<br>
    {len(HASIL)} DAS · {int(MOD.shape[0]):,} kecamatan dimodelkan<br>
    Pemicu hujan BMKG ≥ {AMBANG_HUJAN:g} mm/24 jam<br>
    Alur sungai dikeluarkan dari statistik
  </div>
</div>"""))

f_html = f"{DIR_PRODUK}/tinjauan_{SLUG_PERIODE}.html"
peta.save(f_html)
print(f"HTML: {f_html} ({os.path.getsize(f_html)/1e6:.1f} MB)")
print(f"basemap: {', '.join(n for n, *_ in BASEMAP)}")
print(f"overlay: Sungai (Esri Hydro)"
      + (f" · Alur model {_n_kanal:,} garis" if _n_kanal else
         " · Alur model dimatikan (TAMPIL_KANAL_MODEL = False)"))
peta
