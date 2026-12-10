# ═══════════════════════════════════════════════════════════════════════
#  SEL 6 — Fungsi FastFlood, raster hujan, dan klasifikasi  [7 Nov 2026]
#
#  Semua fungsi menerima `cat` (callable pencatat) supaya aman di dalam
#  utas. Default cat=print untuk debugging manual satu DAS.
#
#  Lapisan berkas (sumber banyak kegagalan):
#    tulis_berkas  tulis atomik + fsync — Drive FUSE menulis lazy
#    tif_sah       membedakan "tidak ada" (gagal API) dari "ada tapi belum
#                  terbaca" (sinkronisasi Drive — dicoba lagi)
#    buang_rusak   hapus berkas terpotong supaya diunduh ulang
#
#  Unggahan: Drive sendiri. litterbox mengembalikan HTML dan 0x0.st
#  memblokir unggahan otomatis sejak 15 Okt 2026.
# ═══════════════════════════════════════════════════════════════════════
KODE_ULANGI = {429, 500, 502, 503, 504}


# ───────────────────────── lapisan berkas ────────────────────────────
def tulis_berkas(path, data):
    """Tulis ke Drive dengan aman terhadap sinkronisasi lambat.
    Drive FUSE menulis lazy, sementara GDAL membuka GeoTIFF dengan seek ke
    header di AWAL dan IFD di AKHIR. Jadi: nama sementara → flush+fsync →
    rename atomik, sehingga nama final hanya muncul setelah isinya lengkap."""
    try:
        tmp = f"{path}.part"
        with open(tmp, "wb") as fh:
            fh.write(data); fh.flush(); os.fsync(fh.fileno())
        os.replace(tmp, path)
    except OSError:
        with open(path, "wb") as fh:
            fh.write(data); fh.flush(); os.fsync(fh.fileno())
    return path


def tif_sah(path, min_byte=1000, coba=3, jeda=2.0):
    """True bila GeoTIFF ada, ukurannya wajar, dan benar-benar bisa dibuka.
    TIDAK ADA → False seketika (kegagalan API).
    Ada tapi belum terbaca → dicoba lagi (sinkronisasi Drive)."""
    if not path or not os.path.exists(path):
        return False
    for ke in range(coba):
        try:
            if os.path.getsize(path) > min_byte:
                with rasterio.open(path) as s:
                    if s.width > 0 and s.height > 0:
                        return True
        except Exception:
            pass
        if ke < coba - 1:
            time.sleep(jeda)
    return False


cache_sah    = lambda run_dir: tif_sah(f"{run_dir}/whout.tif")
berkas_cache = lambda run_dir: {n: f"{run_dir}/{n}" for n in os.listdir(run_dir)}


def buang_rusak(path, cat=print):
    """Hapus berkas yang ADA tapi tidak bisa dibuka, supaya diunduh ulang.
    Sel yang dihentikan di tengah unduhan meninggalkan berkas terpotong;
    mengulang PEMBACAAN tidak memperbaikinya."""
    try:
        if path and os.path.exists(path):
            os.remove(path)
            cat(f"      🗑️  buang berkas rusak {os.path.basename(path)}")
            return True
    except Exception as e:
        cat(f"      ⚠️  gagal membuang {os.path.basename(path)}: {type(e).__name__}")
    return False


# ───────────── unggahan raster: Drive milik sendiri ──────────────────
#  [VM] Colab memakai google.colab.auth + googleapiclient. Di VM keduanya
#  diganti rclone, memakai token terenkripsi yang SAMA dengan mount — tidak
#  ada kredensial Google kedua di server. Antarmuka dan pesan log tetap:
#  siapkan_drive(), unggah_drive(), hapus_unggahan(), bersihkan_unggahan().
#
#  Perbedaan yang disengaja:
#  · Folder sementara kini DI DALAM folder data (remote dikunci ke
#    Peringatan_Dini_Banjir_Data lewat root_folder_id), bukan di root
#    My Drive seperti di Colab.
#  · Nama berkas diberi awalan acak 8 karakter: rclone bekerja per PATH,
#    jadi dua unggahan bernama sama akan saling menimpa / ikut terhapus.
#  · Hapus PERMANEN (--drive-use-trash=false), setara files().delete().
#  Butuh RCLONE_CONFIG_PASS di lingkungan proses (diisi mulai_run.sh).
import logging, subprocess, uuid
logging.getLogger("google_auth_httplib2").setLevel(logging.ERROR)

NAMA_FOLDER_TMP = "_ff_raster_tmp"
RCLONE_REMOTE   = os.environ.get("RCLONE_REMOTE", "gdrive")
_kunci_unggah   = threading.Lock()
PETA_UNGGAHAN   = {}          # url -> path remote, untuk dihapus setelah dipakai


def _rclone(*arg, timeout=900):
    r = subprocess.run(["rclone", *arg, "--drive-use-trash=false"],
                       capture_output=True, text=True, timeout=timeout,
                       stdin=subprocess.DEVNULL)   # jangan pernah menunggu password
    if r.returncode != 0:
        raise RuntimeError(f"rclone {arg[0]}: {r.stderr.strip()[-200:]}")
    return r.stdout.strip()


def siapkan_drive():
    """Pastikan folder sementara ada. Dipanggil sekali di utas utama."""
    tujuan = f"{RCLONE_REMOTE}:{NAMA_FOLDER_TMP}"
    _rclone("mkdir", tujuan)
    return tujuan

ID_FOLDER_TMP = siapkan_drive()


def unggah_drive(path, percobaan=3, cat=print):
    """Unggah sebagai berkas publik sementara; kembalikan URL byte mentah."""
    for ke in range(1, percobaan + 1):
        try:
            remote = f"{ID_FOLDER_TMP}/{uuid.uuid4().hex[:8]}_{os.path.basename(path)}"
            _rclone("copyto", path, remote)
            tautan = _rclone("link", remote, timeout=120)
            m = re.search(r"(?:id=|/d/)([A-Za-z0-9_-]{10,})", tautan)
            if not m:
                _rclone("deletefile", remote, timeout=120)
                raise RuntimeError(f"tautan tak dikenal: {tautan[:60]}")
            fid = m.group(1)
            url = (f"https://drive.usercontent.google.com/download"
                   f"?id={fid}&export=download")
            with _kunci_unggah:
                PETA_UNGGAHAN[url] = remote
            cat(f"      drive      {fid}")
            return url
        except Exception as e:
            cat(f"      drive      error ({ke}/{percobaan}): "
                f"{type(e).__name__} {str(e)[:60]}")
            if ke < percobaan:
                time.sleep(5 * ke)
    return None


def hapus_unggahan(url, cat=print):
    """Hapus berkas publik segera setelah FastFlood memakainya."""
    with _kunci_unggah:
        remote = PETA_UNGGAHAN.pop(url, None)
    if not remote:
        return False
    try:
        _rclone("deletefile", remote, timeout=120); return True
    except Exception as e:
        cat(f"      ⚠️  gagal menghapus {os.path.basename(remote)}: "
            f"{type(e).__name__}"); return False


def bersihkan_unggahan(sapu_folder=True, cat=print):
    """Jaring pengaman: hapus semua yang tercatat, dan sapu folder sementara
    (sisa sesi yang mati di tengah). Aman dijalankan kapan saja."""
    n = sum(bool(hapus_unggahan(u, cat)) for u in list(PETA_UNGGAHAN))
    if sapu_folder:
        try:
            sisa = [b for b in _rclone("lsf", ID_FOLDER_TMP, "--files-only").splitlines() if b]
            if sisa:
                _rclone("delete", ID_FOLDER_TMP)
                n += len(sisa)
        except Exception as e:
            cat(f"⚠️  sapu folder gagal: {type(e).__name__}")
    cat(f"hapus {n} raster publik dari Drive")
    return n


def _kirim_litterbox(path, nama_f, waktu="24h"):
    with open(path, "rb") as fh:
        return requests.post(
            "https://litterbox.catbox.moe/resources/internals/api.php",
            data={"reqtype": "fileupload", "time": waktu},
            files={"fileToUpload": (nama_f, fh, "image/tiff")},
            timeout=600).text.strip()


def _kirim_tmpfiles(path, nama_f):
    with open(path, "rb") as fh:
        r = requests.post("https://tmpfiles.org/api/v1/upload",
                          files={"file": (nama_f, fh, "image/tiff")}, timeout=600)
    u = (r.json().get("data") or {}).get("url", "")
    return u.replace("tmpfiles.org/", "tmpfiles.org/dl/") if u else None


def unggah(path, waktu="24h", percobaan=2, jeda=15, cat=print):
    """Unggah GeoTIFF dan VERIFIKASI dengan mengunduh balik.

    Verifikasi wajib: bila host mengembalikan HTML atau isi berukuran lain,
    FastFlood menerima URL-nya, gagal membaca raster, lalu melanjutkan
    dengan hujan NOL tanpa pesan galat.
    """
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        cat(f"      {path}: tidak ada/kosong"); return None
    ukuran, nama_f = os.path.getsize(path), os.path.basename(path)

    def verif(u):
        if not u or not str(u).startswith("http"):
            return None
        try:
            c = sesi_unduh().get(u, timeout=120, allow_redirects=True)
        except Exception as e:
            cat(f"        verifikasi gagal: {str(e)[:50]}"); return None
        ct = c.headers.get("content-type", "").split(";")[0]
        ok = (ct in ("image/tiff", "image/tiff-fx", "application/octet-stream")
              and len(c.content) == ukuran)
        cat(f"        {'✓' if ok else '✗'} {ct:26s} {len(c.content):>9,}/{ukuran:,} B")
        return u if ok else None

    host = {"drive"    : lambda: unggah_drive(path, cat=cat),
            "litterbox": lambda: _kirim_litterbox(path, nama_f, waktu),
            "tmpfiles" : lambda: _kirim_tmpfiles(path, nama_f)}
    for putaran in range(percobaan):
        for nama, kirim in host.items():
            try:
                u = kirim()
                if nama != "drive":
                    cat(f"      {nama:10s} {str(u)[:60]}")
                if (v := verif(u)):
                    return v
                if u:
                    hapus_unggahan(u, cat)
            except Exception as e:
                cat(f"      {nama:10s} error: {str(e)[:60]}")
        if putaran < percobaan - 1:
            cat(f"      tunggu {jeda} s…"); time.sleep(jeda)
    return None


# ───────────────────────── model FastFlood ───────────────────────────
def payload_das(bbox, rain, dur, res, inf=None, d_inf=False, mult_inf=None):
    """Memakai `d_dem`, BUKAN `autodem`: autodem hanya menerima
    low/medium/high dan nilai tak dikenal diam-diam menjadi `low`."""
    p = {"d_dem": {"elevation_model_name": DEM_MODEL,
                   "resolution": res, "bbox": bbox},
         "rain": rain if isinstance(rain, dict) else float(round(rain, 3)),
         "dur":  float(dur),
         "noarf": True, "d_lu": True,
         "osmchanshape": True, "pseudomercator": True}
    if inf      is not None: p["inf"]      = float(inf)
    if d_inf:                p["d_inf"]    = True
    if mult_inf is not None: p["mult_inf"] = float(mult_inf)
    return p


def jalankan(payload, tag, timeout=TIMEOUT, pakai_cache=True,
             percobaan=4, jeda_awal=20, cat=print):
    """POST ke run-and-wait, unduh semua berkas hasil ke OUTDIR/tag/.
    Retry hanya untuk 429/5xx; 4xx lain langsung berhenti karena mengulang
    payload salah tidak menolong."""
    run_dir = f"{OUTDIR}/{tag}"
    if pakai_cache and cache_sah(run_dir):
        cat("      ⏭️  cache"); return berkas_cache(run_dir)
    if pakai_cache and os.path.exists(f"{run_dir}/whout.tif"):
        cat("      ♻️  cache korup — dijalankan ulang")
    os.makedirs(run_dir, exist_ok=True)

    for ke in range(1, percobaan + 1):
        if BERHENTI.is_set():
            cat("      ⛔ dihentikan"); return {}
        antre_luncur()
        t0, r = time.time(), None
        try:
            r = sesi().post(f"{API_BASE}/v1/model/run-and-wait",
                            json=payload, timeout=timeout)
        except requests.exceptions.Timeout:
            cat(f"      ⏱️  timeout ({ke}/{percobaan})")
        except requests.exceptions.RequestException as e:
            cat(f"      🔌 {type(e).__name__} ({ke}/{percobaan})")

        if r is not None and r.status_code == 200:
            hasil = {}
            for f in r.json().get("data", {}).get("files", []):
                if not f.get("href"):
                    continue
                p = f"{run_dir}/{f['name']}"
                tulis_berkas(p, sesi_unduh().get(f["href"], timeout=300).content)
                hasil[f["name"]] = p
            cat(f"      ✅ {len(hasil)} file, {time.time()-t0:.0f} s"
                + (f"  (coba {ke})" if ke > 1 else ""))
            return hasil

        if r is not None:
            cat(f"      ❌ HTTP {r.status_code} ({ke}/{percobaan})")
            try:    cat("         " + json.dumps(r.json())[:250])
            except Exception: cat("         " + r.text[:250])
            if r.status_code not in KODE_ULANGI:
                return {}
            tunggu = float(r.headers.get("Retry-After", 0) or 0) or \
                     jeda_awal * (2 ** (ke-1)) * (0.8 + 0.4*random.random())
        else:
            tunggu = jeda_awal * (2 ** (ke-1)) * (0.8 + 0.4*random.random())
        if ke < percobaan:
            cat(f"      ⏳ tunggu {tunggu:.0f} s…"); time.sleep(tunggu)
    return {}


def infil_efektif(run_dir):
    """Infiltrasi AKTUAL (mm/jam) = min(kapasitas, pasokan). NOL padahal
    hujan > 0 berarti FastFlood memodelkan hujan nol — penanda raster
    tidak terbaca."""
    p = f"{run_dir}/stdout.txt"
    if not os.path.exists(p):
        return None
    m = re.findall(r"infil total \(avg mm/h\):\s*([\d.]+)", open(p).read())
    return float(m[-1]) if m else 0.0


def raster_hujan_hari(hari, dem_path, out_tif, nodata=0.0, cat=print):
    """Intensitas hujan (mm/jam) hari ke-`hari`, di-warp ke grid DEM.

    DIMENSI WAJIB IDENTIK dengan DEM domain; kalau tidak, FastFlood
    mengabaikan raster tanpa pesan dan memodelkan hujan = 0.

    Profil DIBANGUN SENDIRI, bukan diwarisi DEM: profil DEM membawa tata
    letak strip/tiling yang mematikan kompresi. predictor=3 menyusutkan
    medan mulus hasil resample dari grid 0,25° sebanyak 39–49×, LOSSLESS.
    """
    peta    = np.nan_to_num(TP24[hari-1], nan=0.0).astype("float32") / BAGI_DUR
    src_tr  = from_origin(LONV[0] - DLON/2, LATV[-1] + DLAT/2, DLON, DLAT)
    src_arr = peta[::-1, :]
    with rasterio.open(dem_path) as dem:
        dst_tr, dst_crs, H, Wd = dem.transform, dem.crs, dem.height, dem.width
    keluar = np.zeros((H, Wd), "float32")
    reproject(source=src_arr, destination=keluar,
              src_transform=src_tr, src_crs="EPSG:4326",
              dst_transform=dst_tr, dst_crs=dst_crs,
              resampling=getattr(Resampling, RESAMPLE_HUJAN), dst_nodata=nodata)
    prof = dict(driver="GTiff", width=Wd, height=H, count=1, dtype="float32",
                crs=dst_crs, transform=dst_tr, nodata=nodata,
                compress="deflate", predictor=PREDICTOR_HUJAN)
    with rasterio.open(out_tif, "w", **prof) as dst:
        dst.write(keluar, 1)
    _mb = max(os.path.getsize(out_tif) / 1e6, 1e-6)
    cat(f"      raster {Wd}×{H} | {keluar.min():.2f}–{keluar.max():.2f} mm/jam "
        f"| rata2 {keluar.mean():.2f} | {_mb:.1f} MB "
        f"({Wd*H*4/1e6/_mb:.0f}× lebih kecil dari mentah)")
    return out_tif


# ───────────────────── topeng & klasifikasi status ───────────────────
def baca_channel(p_ch):
    """[VM] Baca channel.geojson PER FITUR → (GeoDataFrame EPSG:4326, n_rusak).

    Sejak ±1 Des 2026 berkas channel dari FastFlood memuat LineString bertitik
    tunggal. pyogrio/fiona menolak SELURUH berkas karenanya
    (GEOSException: point array must contain 0 or >1 elements), sehingga
    topeng sungai kosong dan air di alur terhitung genangan. Di sini fitur
    dibaca satu per satu; yang tak sah dibuang dan dihitung. Garis 1 titik
    tak punya panjang, jadi membuangnya tidak mengubah topeng secara berarti.
    """
    g = json.load(open(p_ch, encoding="utf-8"))
    nama_crs = str(((g.get("crs") or {}).get("properties") or {}).get("name", ""))
    if nama_crs and not any(k in nama_crs for k in ("CRS84", "4326")):
        raise ValueError(f"CRS channel tak dikenal: {nama_crs}")
    geoms, rusak = [], 0
    for ft in g.get("features") or []:
        gm = (ft or {}).get("geometry")
        if not gm:
            continue
        try:
            s = _shape(gm)
        except Exception:
            rusak += 1
            continue
        if not s.is_empty:
            geoms.append(s)
    return gpd.GeoDataFrame(geometry=geoms, crs=4326), rusak


def topeng_lengkap(run_dir, das_geom, cat=print):
    """(kedalaman, transform, crs, sah, kanal) — SEKALI baca whout.tif.

    sah   = di dalam DAS, nilai berhingga, < D_MAKS_SAH. Kanal BELUM dibuang.
    kanal = mask alur sungai OSM yang dibuffer res*BUF_KANAL.

    Keduanya dipisah supaya pemanggil bisa memilih: Sel 8 memakai
    sah & ~kanal untuk statistik, Sel 10 memakai sah untuk BENTUK poligon
    tetapi kanal untuk LUAS. Domain melar ke batas ubin DEM (terukur median
    5,2× dan maksimum 23×), jadi pemotongan ke poligon DAS itu WAJIB.
    """
    with rasterio.open(f"{run_dir}/whout.tif") as s:
        d = s.read(1).astype("float32")
        if s.nodata is not None:
            d[d == s.nodata] = np.nan
        tr, crs, res = s.transform, s.crs, abs(s.transform.a)
        gd = gpd.GeoSeries([das_geom], crs="EPSG:4326").to_crs(crs).iloc[0]
        dalam = rasterize([(gd, 1)], out_shape=d.shape, transform=tr,
                          fill=0, dtype="uint8").astype(bool)
    sah = np.isfinite(d) & dalam & (d < D_MAKS_SAH)

    kanal = np.zeros(d.shape, bool)
    p_ch = f"{run_dir}/channel.geojson"
    # DAS tanpa alur OSM menghasilkan berkas 0 byte → GDAL melempar error.
    if os.path.exists(p_ch) and os.path.getsize(p_ch) > 0:
        try:
            ch, _rusak = baca_channel(p_ch)          # [VM] dulu gpd.read_file → B2
            if _rusak:
                cat(f"      ℹ️  channel: {_rusak} garis tak sah dibuang, {len(ch)} dipakai")
            ch = ch.to_crs(crs)
            ch = ch[ch.geometry.notna() & ~ch.geometry.is_empty]
            if len(ch):
                kanal = rasterize(
                    [(g, 1) for g in ch.geometry.buffer(res*BUF_KANAL)],
                    out_shape=d.shape, transform=tr, fill=0,
                    dtype="uint8").astype(bool)
        except Exception as e:
            cat(f"      ⚠️  channel.geojson tidak terbaca ({type(e).__name__})")
    return d, tr, crs, sah, kanal


def topeng(run_dir, das_geom, buang_kanal=True, cat=print):
    """Pembungkus lama, perilaku tidak berubah — Sel 8 memakai ini apa adanya."""
    d, tr, crs, sah, kanal = topeng_lengkap(run_dir, das_geom, cat=cat)
    return d, tr, crs, (sah & ~kanal) if buang_kanal else sah


def klasifikasi(row):
    """Matriks kedalaman × cakupan; ambil status TERTINGGI yang terpicu."""
    terbaik = "NORMAL"
    for kd in ("dalam", "sedang", "dangkal"):
        frac = row.get(f"frac_{kd}", 0.0)
        for kc, batas in CAKUPAN:
            if frac >= batas:
                st = MATRIKS_STATUS[kd][kc]
                if URUT_STATUS[st] > URUT_STATUS[terbaik]:
                    terbaik = st
                break
    return terbaik


def status_kecamatan(run_dir, das_geom, kec_gdf, cat=print):
    """Statistik genangan dan status per kecamatan di dalam satu DAS."""
    d, tr, crs, sah = topeng(run_dir, das_geom, buang_kanal=BUANG_KANAL, cat=cat)
    luas_sel = abs(tr.a * tr.e)
    g = kec_gdf.to_crs(crs)
    baris = []
    for _, row in g.iterrows():
        m = rasterize([(row.geometry, 1)], out_shape=d.shape, transform=tr,
                      fill=0, dtype="uint8").astype(bool) & sah
        r = {"KEC_ID": row["KEC_ID"], "LABEL": row["LABEL"],
             KEC_KAB: row[KEC_KAB], KEC_PROV: row[KEC_PROV],
             "frac_das": round(float(row["frac_das"]), 3)}
        if m.sum() == 0:
            r.update(d_p95=0.0, d_maks=0.0, genangan_km2=0.0,
                     **{f"frac_{k}": 0.0 for k in AMBANG_STATUS},
                     **{f"luas_{k}": 0.0 for k in AMBANG_STATUS})
        else:
            v  = d[m]
            bs = v > D_MIN_TAMPIL
            dk = bs & (v < AMBANG_STATUS["sedang"])
            md = (v >= AMBANG_STATUS["sedang"]) & (v < AMBANG_STATUS["dalam"])
            dl =  v >= AMBANG_STATUS["dalam"]
            r["d_p95"]  = float(np.percentile(v, 95))
            r["d_maks"] = float(v.max())
            r["frac_dangkal"] = float(dk.mean())
            r["frac_sedang"]  = float(md.mean())
            r["frac_dalam"]   = float(dl.mean())
            r["luas_dangkal"] = float(dk.sum() * luas_sel / 1e6)
            r["luas_sedang"]  = float(md.sum() * luas_sel / 1e6)
            r["luas_dalam"]   = float(dl.sum() * luas_sel / 1e6)
            r["genangan_km2"] = float(bs.sum() * luas_sel / 1e6)
        baris.append(r)
    df = pd.DataFrame(baris).set_index("KEC_ID")
    df["status"] = df.apply(klasifikasi, axis=1)
    return df


# ── ringkasan per DAS, dibangun ulang dari checkpoint ────────────────
def ringkas_das():
    """Ringkasan per DAS dari HASIL (checkpoint) digabung atribut GEOM_CAL.
    Menggantikan INFO_DAS, yang hanya terisi untuk DAS yang dijalankan di
    sesi ini — dengan fungsi ini Sel 8–11 bisa jalan tanpa run ulang."""
    baris = []
    for nd, st in HASIL.items():
        amb = lambda k, d=None: (st[k].iloc[0] if k in st.columns and len(st) else d)
        g = GEOM_CAL.loc[nd] if nd in GEOM_CAL.index else None
        baris.append({
            "NAMA_DAS": nd,
            "provinsi": (str(g.provinsi) if g is not None else "—"),
            "kat_pdcht": int(amb("kat_pdcht", 0) or 0),
            "luas_km2": (round(float(g.luas_km2), 1) if g is not None else np.nan),
            "luas_bbox_km2": (float(g.luas_bbox_km2) if g is not None else np.nan),
            "msel": (float(g.msel) if g is not None else np.nan),
            "res": str(amb("res", "")), "n_kec": int(len(st)),
            "hari_maks": int(amb("hari_maks", 0) or 0),
            "tgl_maks": str(amb("tgl_maks", "")),
            "sel_maks_mm": float(amb("sel_maks_mm", 0.0) or 0.0),
            "r24_mm": float(amb("r24_mm", 0.0) or 0.0),
            "rain_mmh": float(amb("rain_mmh", 0.0) or 0.0),
            "inf_aktual": amb("inf_aktual"),
            "genangan_km2": (round(float(st["genangan_km2"].sum()), 3)
                             if "genangan_km2" in st.columns else np.nan),
            "irisan_km2": (float(g.irisan_km2) if g is not None else np.nan),
            "frac_warn": (float(g.frac_warn) if g is not None else np.nan),
            "tag": amb("tag"),
        })
    return pd.DataFrame(baris).set_index("NAMA_DAS")


def bangun_geom_das():
    """GEOM_DAS dari HASIL + GEOM_CAL, tidak bergantung sesi berjalan."""
    return {nd: GEOM_CAL.loc[nd].geometry for nd in HASIL if nd in GEOM_CAL.index}


print("fungsi siap:")
print("  berkas : tulis_berkas, tif_sah, cache_sah, berkas_cache, buang_rusak")
print("  unggah : unggah (drive→litterbox→tmpfiles), hapus_unggahan,"
      " bersihkan_unggahan")
print("  model  : payload_das, jalankan, infil_efektif, raster_hujan_hari")
print("  status : topeng_lengkap, topeng, klasifikasi, status_kecamatan")
print("  rekap  : ringkas_das, bangun_geom_das")
