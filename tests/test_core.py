"""Doğrulama testi: Image_392 (FITC) + Image_393 (DAPI) için Fiji ile doğrulanmış değerler.

Arayüz değişse de hesaplamaların aynı kaldığını kontrol eder.
Çalıştırma:  .venv/bin/python tests/test_core.py
Örnek görüntüler repoda yok (yayımlanmamış veri); ornek/ klasörüne kopyalanmalıdır.
"""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import core  # noqa: E402

FITC = ROOT / "ornek" / "Image_392.jpg"
DAPI = ROOT / "ornek" / "Image_393.jpg"


class Skip(Exception):
    """Test için gereken veri yok (betik olarak çalıştırınca 'atlandı' yazılır)."""


def require_private():
    """Yayımlanmamış örnek görüntüler (ornek/) gereken testler: yoksa atlanır (pytest'te de)."""
    if not (FITC.exists() and DAPI.exists()):
        try:
            import pytest
        except ImportError:
            raise Skip("ornek/ yok (yayımlanmamış görüntüler)")
        pytest.skip("ornek/ yok (yayımlanmamış görüntüler)")

# (Area µm², Mean, IntDen) — 2026-10-31, DAPI modu, varsayılan ayarlar
EXPECTED = [(498.26, 146.71, 73097.7), (475.80, 139.17, 66216.8)]


def run_default_pipeline():
    fitc_arr, meta = core.load_image(str(FITC))
    dapi_arr = core.load_image(str(DAPI))[0]
    sb = core.detect_scale_bar(fitc_arr)
    upp = 20.0 / sb.bar_px
    exclude = np.zeros(fitc_arr.shape[:2], bool)
    if sb.found:
        y0, y1, x0, x1 = sb.bbox
        exclude[y0:y1, x0:x1] = True
    fitc_ch = core.get_channel(fitc_arr, "G")
    dapi_ch = core.get_channel(dapi_arr, "B")
    nuclei = core.segment_nuclei(dapi_ch, upp, exclude, 15.0, 10.0, split=True)
    labels, th = core.segment_cells(fitc_ch, upp, exclude, nuclei, "Li", 1.0, 50.0)
    boxes = core.auto_background_boxes(fitc_ch, labels > 0, exclude, 50, 3, signal_thresh=th * 0.3)
    bg = core.measure_backgrounds(fitc_ch, boxes, upp ** 2, meta["max_value"])
    ids = [int(i) for i in np.setdiff1d(np.unique(labels), [0])]
    cells = core.measure_cells(fitc_ch, labels, ids, float(bg["Mean"].mean()), upp,
                               meta["max_value"], nuclei)
    return sb, upp, cells, bg


def test_analyze_matches_manual_pipeline():
    """core.analyze() (masaüstü sürümün kullandığı akış) adım adım akışla birebir aynı olmalı."""
    require_private()
    sb, upp, cells_ref, bg_ref = run_default_pipeline()
    fitc_arr, meta = core.load_image(str(FITC))
    a = core.analyze(fitc_arr, meta, core.load_image(str(DAPI))[0], core.Settings(nuc_method="otsu"))
    assert a.um_per_px == upp and a.segmentation_mode == "DAPI nuclei"
    assert a.objective[0] == 40
    cells, bg, _ = core.background_and_measure(a, a.cell_ids)
    assert np.array_equal(cells[["Area", "Mean", "IntDen", "CTCF"]].to_numpy(),
                          cells_ref[["Area", "Mean", "IntDen", "CTCF"]].to_numpy())
    assert np.array_equal(bg["Mean"].to_numpy(), bg_ref["Mean"].to_numpy())


def test_image_392():
    require_private()
    sb, upp, cells, bg = run_default_pipeline()
    assert sb.bar_px == 138, sb.bar_px
    assert abs(upp - 0.1449) < 1e-4
    assert len(cells) == 2, len(cells)
    got = sorted(zip(cells["Area"], cells["Mean"], cells["IntDen"]), reverse=True)
    for (a, m, i), (ea, em, ei) in zip(got, EXPECTED):
        assert abs(a - ea) < 0.01, (a, ea)
        assert abs(m - em) < 0.01, (m, em)
        assert abs(i - ei) < 0.1, (i, ei)
    assert np.allclose(cells["CTCF"], cells["IntDen"] - cells["Area"] * bg["Mean"].mean())


def test_v2_bright_core_nuclei():
    """v2 çekirdek algılaması (parlak çekirdek gövdesi). Değerler 2026-10-31 tarihli; elle çizimle
    karşılaştırma: Dice 0.938 / 0.932, CTCF farkı +1.3 % / +4.7 % (v1: 0.935 / 0.918, −1.9 % / +8.0 %)."""
    require_private()
    fitc_arr, meta = core.load_image(str(FITC))
    a = core.analyze(fitc_arr, meta, core.load_image(str(DAPI))[0], core.Settings(nuc_method="bright_core"))
    assert int(a.nuclei.max()) == 2 and len(a.cell_ids) == 2
    nuc = sorted(np.bincount(a.nuclei.ravel())[1:] * a.um_per_px ** 2)
    assert abs(nuc[0] - 354.3) < 1 and abs(nuc[1] - 383.1) < 1, nuc
    cells, _, _ = core.background_and_measure(a, a.cell_ids)
    for got, exp in zip(cells[["Area", "CTCF"]].to_numpy(), [(483.78, 70910.71), (490.28, 68403.86)]):
        assert abs(got[0] - exp[0]) < 0.01 and abs(got[1] - exp[1]) < 0.1, (got, exp)


def test_v2_local_nuclei():
    """v2 varsayılan çekirdek algılaması ('local', 2026-11-01). Image_392 elle çizime göre Dice 0.943/0.938;
    20× kümelerde (Image_287) bright_core 4 çekirdek bulurken local ≥ 40 bulmalı."""
    require_private()
    fitc_arr, meta = core.load_image(str(FITC))
    a = core.analyze(fitc_arr, meta, core.load_image(str(DAPI))[0])
    assert a.nuc_method == "local" and int(a.nuclei.max()) == 2 and len(a.cell_ids) == 2
    cells, _, _ = core.background_and_measure(a, a.cell_ids)
    for got, exp in zip(cells[["Area", "CTCF"]].to_numpy(), [(478.58, 70203.38), (495.48, 69111.2)]):
        assert abs(got[0] - exp[0]) < 0.01 and abs(got[1] - exp[1]) < 0.1, (got, exp)
    p286, p287 = ROOT / "ornek" / "Image_286.jpg", ROOT / "ornek" / "Image_287.jpg"
    if p286.exists():
        f, m = core.load_image(str(p286))
        a = core.analyze(f, m, core.load_image(str(p287))[0])
        assert int(a.nuclei.max()) >= 40, a.nuclei.max()


def test_scale_label_reading():
    """Ölçek etiketi okunmalı: 20 µm (40×) ve 50 µm (20×). 2026-10-31 öncesi hep 20 varsayılıyordu →
    50 µm'lik görüntülerde alan 6.25 kat küçük çıkıyordu."""
    require_private()
    a, _ = core.load_image(str(FITC))
    assert core.read_scale_label(a, core.detect_scale_bar(a)) == 20.0
    p50 = ROOT / "ornek" / "Image_286.jpg"
    if p50.exists():
        a, m = core.load_image(str(p50))
        an = core.analyze(a, m)
        assert an.bar_um == 50.0 and an.bar_um_source == "label"
        assert abs(an.um_per_px - 50 / 172) < 1e-9 and an.objective[0] == 20


def test_report_exports(tmp=None):
    """Biriken tablo: aynı görüntü yeniden eklenince üzerine yazılır; Excel 4 sayfa; istatistik doğru."""
    import tempfile
    import pandas as pd
    from scipy import stats as sps
    import report
    rng = np.random.default_rng(1)
    res = pd.DataFrame()
    for g, mu in (("Kontrol", 100.0), ("İlaç", 140.0)):
        for k in range(2):
            cells = pd.DataFrame({"Cell": range(1, 6), "Area_unit": "µm²", "Area": 400.0,
                                  "CTCF": rng.normal(mu, 10, 5)})
            res = report.add_image(res, cells, {"Group": g, "Image": f"{g}{k}.jpg", "Image_path": f"/x/{g}{k}.jpg"})
    assert len(res) == 20
    again = pd.DataFrame({"Cell": [1], "Area_unit": "µm²", "Area": 1.0, "CTCF": 1.0})
    res2 = report.add_image(res, again, {"Group": "Kontrol", "Image": "Kontrol0.jpg", "Image_path": "/x/Kontrol0.jpg"})
    assert len(res2) == 16
    _, txt = report.plot(res, "CTCF")
    p = sps.ttest_ind(res.CTCF[res.Group == "Kontrol"], res.CTCF[res.Group == "İlaç"], equal_var=False).pvalue
    assert report.p_fmt(p) in txt
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "t.xlsx"
        report.write_excel(path, res, pd.DataFrame({"BG": [1]}), "test")
        with pd.ExcelFile(path) as x:  # Windows açık dosyayı silmez: kapatılmalı
            assert x.sheet_names == ["Cells", "Group_summary", "Image_means", "Background", "Methods"]
            assert len(pd.read_excel(x, "Cells")) == 20
            assert pd.read_excel(x, "Group_summary")["n"].tolist() == [10, 10]


def test_batch_pairing():
    """Klasör eşleştirme: doğru çift eşleşir; başka alanın DAPI'si (numara ardışık olsa da) eşleşmez;
    EXIF'siz (merge/yeniden kaydedilmiş) JPEG atlanır."""
    require_private()
    import shutil
    import tempfile
    from PIL import Image
    import batch
    p286, p287 = ROOT / "ornek" / "Image_286.jpg", ROOT / "ornek" / "Image_287.jpg"
    if not p286.exists():
        return
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "A").mkdir(); (d / "B").mkdir()
        shutil.copy(FITC, d / "A" / "Image_392.jpg"); shutil.copy(DAPI, d / "A" / "Image_393.jpg")
        shutil.copy(FITC, d / "B" / "Image_10.jpg"); shutil.copy(p287, d / "B" / "Image_11.jpg")  # farklı alan
        Image.open(p286).save(d / "B" / "Image_20-21.jpg")                                       # EXIF'siz
        items = {(it.group, it.fitc.name if it.fitc else None): it for it in batch.scan(d)}
        a = items[("A", "Image_392.jpg")]
        assert a.dapi.name == "Image_393.jpg" and a.status == "ready"
        b = items[("B", "Image_10.jpg")]
        assert b.dapi is None and b.status == "no_dapi", b
        assert items[("B", "Image_20-21.jpg")].status == "skipped" and not items[("B", "Image_20-21.jpg")].use
        an, cells, _ = batch.measure(a, core.Settings())
        assert len(cells) == 2


def test_group_statistics():
    """Kontrol seçimi, Dunnett (elle hesapla aynı), deney düzeyi, karışık objektif uyarısı."""
    import pandas as pd
    from scipy import stats as sps
    import report
    rng = np.random.default_rng(3)
    rows = []
    for g, mu, obj in (("Uygulama1", 105, 40), ("Kontrol", 100, 40), ("Uygulama2", 150, 40)):
        for e in (1, 2, 3):
            for c in range(6):
                rows.append(dict(Group=g, Experiment=e, Image_path=f"{g}/{e}", CTCF=rng.normal(mu + 8 * e, 15),
                                 Area_unit="µm²", Objective=obj))
    r = pd.DataFrame(rows)
    groups, data, txt, pairs = report.compare(r, "CTCF", "experiment", control="Kontrol")
    assert groups[0] == "Kontrol" and [len(d) for d in data] == [3, 3, 3]
    agg = r.groupby(["Group", "Experiment"]).CTCF.mean()
    ref = sps.dunnett(agg["Uygulama1"].values, agg["Uygulama2"].values, control=agg["Kontrol"].values,
                      random_state=0).pvalue
    assert np.allclose([p for _, _, p in pairs], ref)
    assert "Dunnett" in txt and "objektif" not in txt
    r.loc[r.Group == "Uygulama2", "Objective"] = 20
    assert "Farklı objektifler" in report.compare(r, "CTCF", "image", control="Kontrol")[2]
    assert "yalancı tekrar" in report.compare(r, "CTCF", "cell", control="Kontrol")[2]


def test_manual_edits():
    """Elle düzeltme: birleştir/böl alanı korur, sil kaldırır, çiz ImageJ çokgen kuralıyla piksel ekler."""
    require_private()
    from skimage import measure
    fitc_arr, meta = core.load_image(str(FITC))
    a = core.analyze(fitc_arr, meta, core.load_image(str(DAPI))[0])
    L = a.labels
    M = core.merge_cells(L, 1, 2)
    assert set(np.unique(M)) == {0, 1} and (M > 0).sum() == (L > 0).sum()
    r = {p.label: p for p in measure.regionprops(L)}
    y0, _, y1, _ = r[1].bbox
    cx = int(r[1].centroid[1])
    S, split = core.split_cells(L, [(cx, y0 - 5), (cx, y1 + 5)])
    assert split == [1] and len(np.unique(S)) == 4 and (S > 0).sum() == (L > 0).sum()
    assert set(np.unique(core.delete_cell(L, 2))) == {0, 1}
    A, cid = core.add_cell(L, [(100, 100), (200, 100), (200, 200), (100, 200)])
    assert cid == 3 and (A == cid).sum() == 100 * 100
    a2 = core.relabeled(a, S)
    assert a2.cell_ids == [1, 2, 3] and a2.labels is S


def test_brush_and_reshape():
    """Fırça ve kenar çekme (v2.3): var olan hücrenin sınırını düzeltir, hücre numarasını korur.

    Sentetik iki hücre; birinde dışarı taşan 10x18 px'lik hatalı çıkıntı var. Her iki aracın da
    çıkıntıyı temizlemesi, hücreyi büyütebilmesi ve hiçbir hücreyi kopuk parçaya bölmemesi beklenir.
    """
    from skimage import measure

    def scene():
        L = np.zeros((120, 160), int)
        L[20:80, 20:70] = 1
        L[20:80, 90:140] = 2
        L[45:55, 70:88] = 1          # hücre 1'in hatalı çıkıntısı
        return L

    def connected(L):
        return all(measure.label(L == c).max() == 1 for c in np.unique(L) if c)

    L = scene()
    a1 = int((L == 1).sum())

    # Fırça — sil: çıkıntının üzerinden geç; hücre 1 küçülür, hücre 2'ye dokunulmaz
    out, changed = core.paint_cell(L, [(x, 50.0) for x in range(70, 89)], 1, radius_px=6, erase=True)
    assert changed and (out == 1).sum() < a1 and (out == 2).sum() == (L == 2).sum() and connected(out)

    # Fırça — ekle: hücre 1 büyür, numarası aynı kalır
    out, changed = core.paint_cell(L, [(x, 30.0) for x in range(60, 80)], 1, radius_px=5)
    assert changed and (out == 1).sum() > a1 and set(np.unique(out)) == {0, 1, 2}

    # Fırça — hücreden kopuk yere boyarsa leke bırakmaz (eski sahibine geri verir)
    out, changed = core.paint_cell(L, [(x, 110.0) for x in range(30, 50)], 1, radius_px=4)
    assert not changed and np.array_equal(out, L)

    # Kenar çekme — içeri: çıkıntının dibinden yay → hücre küçülür
    out, cid = core.reshape_cell(L, [(70.0, y) for y in range(40, 61)])
    assert cid == 1 and (out == 1).sum() < a1 and connected(out)

    # Kenar çekme — dışarı: hücre 2'nin kenarından dışarı kavis → hücre büyür
    out, cid = core.reshape_cell(L, [(90.0, 30.0), (87.0, 35.0), (85.0, 45.0),
                                     (85.0, 55.0), (87.0, 65.0), (90.0, 70.0)])
    assert cid == 2 and (out == 2).sum() > (L == 2).sum() and connected(out)

    # Hiçbir hücrenin yakınında olmayan yay hiçbir şeyi değiştirmez
    out, cid = core.reshape_cell(L, [(5.0, y) for y in range(100, 115)])
    assert cid == 0 and np.array_equal(out, L)

    # Komşunun üzerine taşan düzeltme komşuyu parçalamaz
    out, cid = core.reshape_cell(L, [(88.0, 20.0), (95.0, 35.0), (95.0, 45.0), (88.0, 60.0)])
    assert cid and set(np.unique(out)) == {0, 1, 2} and connected(out)


def test_fiji_bridge():
    """Fiji kuruluysa: aynı ROI'leri Fiji'nin kendi Measure motoru (Analyzer) ölçer → birebir aynı olmalı."""
    require_private()
    import tempfile
    import fiji
    exe = fiji.find_fiji()
    if exe is None:
        print("  (Fiji bulunamadı — Fiji köprüsü testi atlandı)")
        return
    fitc_arr, meta = core.load_image(str(FITC))
    a = core.analyze(fitc_arr, meta, core.load_image(str(DAPI))[0])
    cells, bg, boxes = core.background_and_measure(a, a.cell_ids)
    with tempfile.TemporaryDirectory() as d:
        tif, rois = fiji.write_package(Path(d), a, a.cell_ids, boxes, "t")
        df, ver = fiji.measure_in_fiji(exe, tif, rois, a.um_per_px)
    cmp = fiji.compare(cells, bg, df)
    whole = cmp[cmp["ROI"].str.startswith(("Cell_", "BG_"))]
    assert len(whole) == 5 and not whole.dropna(axis=1, how="all").isna().any().any(), cmp
    # çekirdek/sitoplazma bölmeleri: Fiji etiket görüntüsünden kendi seçimini yapıp ölçer; N/C Fiji değerlerinden
    nuc = cmp[cmp["ROI"].str.startswith("Nuc_")]
    assert len(nuc) == 2 and len(cmp[cmp["ROI"].str.startswith("Cyto_")]) == 2, cmp
    assert nuc["NC_ratio (Fiji)"].notna().all() and fiji.unmatched(cmp) == 0
    assert cmp["Max diff (%)"].max() < 1e-3, cmp[["ROI", "Max diff (%)"]]


def test_translations():
    """İngilizce arayüz: koddaki her T("…") metninin çevirisi var, yer tutucular iki dilde aynı, ve T() dışında
    Türkçe arayüz metni kalmamış (ürün adı ve kontrol grubu anahtar kelimesi hariç)."""
    import ast
    import json
    import re
    import i18n
    en = json.loads((ROOT / "locales" / "en.json").read_text(encoding="utf-8"))
    ph = re.compile(r"\{[^{}]*\}")
    trc = re.compile(r"[çğıöşüÇĞİÖŞÜ]")
    allowed = {"ilaçsız"}
    missing, leftover = [], []
    for f in ("desktop.py", "report.py", "fiji.py"):
        tree = ast.parse((ROOT / f).read_text(encoding="utf-8"))
        inside, docs = set(), set()
        for n in ast.walk(tree):
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body and \
                    isinstance(n.body[0], ast.Expr) and isinstance(getattr(n.body[0], "value", None), ast.Constant):
                docs.add(id(n.body[0].value))
            if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "T":
                for m in ast.walk(n):
                    inside.add(id(m))
                if n.args and isinstance(n.args[0], ast.Constant) and n.args[0].value not in en:
                    missing.append(n.args[0].value[:60])
            if isinstance(n, ast.Assign) and any(getattr(t, "id", "") in ("LEVELS", "COMPARISONS", "PLOT_KINDS")
                                                  for t in n.targets):
                for v in getattr(n.value, "values", []):  # yalnızca etiketler; anahtarlar iç kod
                    if isinstance(v, ast.Constant) and v.value not in en:
                        missing.append(v.value[:60])
                for m in ast.walk(n.value):
                    inside.add(id(m))
            if isinstance(n, ast.Assign) and any(getattr(t, "id", "") in ("MEASURE_GROOVY", "OPEN_MACRO")
                                                  for t in n.targets):
                for m in ast.walk(n.value):
                    inside.add(id(m))
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in inside | docs \
                    and trc.search(n.value) and n.value not in allowed \
                    and "ICC CTCF Ölçer" not in n.value:  # eski ad (özel isim) çevrilmez
                leftover.append(f"{f}:{n.lineno} {n.value[:50]}")
    bad_ph = [k[:50] for k, v in en.items() if sorted(ph.findall(k)) != sorted(ph.findall(v))]
    assert not missing, f"çevirisi yok: {missing}"
    assert not leftover, f"T() dışında Türkçe metin: {leftover}"
    assert not bad_ph, f"yer tutucu uyuşmazlığı: {bad_ph}"
    i18n.set_language("en")
    assert i18n.T("Hücre sayısı") == "Cell count"
    i18n.set_language("tr")
    assert i18n.T("Hücre sayısı") == "Hücre sayısı"


def test_chance_corrected_pairing():
    """Kalabalık alanda (hücreler görüntünün ~%50'si) başka alana ait DAPI ham oranla ~%55 örtüşür ve eşleşiyordu.
    Şansa göre düzeltilmiş skorla reddedilmeli; doğru çift ≈ 1 almalı (samples/Image_11305/06, 11323/22)."""
    require_private()
    import shutil
    import tempfile
    import batch
    names = ["Image_11305.jpg", "Image_11306.jpg", "Image_11322.jpg", "Image_11323.jpg"]
    if not all((ROOT / "ornek" / n).exists() for n in names):
        return
    with tempfile.TemporaryDirectory() as d:
        for n in names:
            shutil.copy(ROOT / "ornek" / n, Path(d) / n)
        items = {it.fitc.name if it.fitc else it.dapi.name: it for it in batch.scan(Path(d), recursive=False)}
    assert items["Image_11305.jpg"].status == "ready" and items["Image_11305.jpg"].overlap > 0.9
    assert items["Image_11323.jpg"].status == "no_dapi" and items["Image_11323.jpg"].overlap < 0.3
    assert items["Image_11322.jpg"].reason == "unpaired_dapi"


def test_scale_bar_hard_cases():
    """Köşede kutudan büyük doymuş beyaz hücre (Image_10841; eski yöntem 65 px buldu) ve kutuya değen parlak hücre
    (Image_14164; etiket okunamıyordu): ikisinde de 20 µm / 137 px okunmalı. Bu arşivde kutu daha büyük
    (çubuk ~9 px, kutu 68 px) — Image_392'deki küçük kutu (3 px / 31 px) da aynı kodla okunur."""
    require_private()
    for name in ("Image_10841.jpg", "Image_14164.jpg"):
        p = ROOT / "ornek" / name
        if not p.exists():
            continue
        a, _ = core.load_image(str(p))
        sb = core.detect_scale_bar(a)
        assert sb.bar_px == 137 and core.read_scale_label(a, sb) == 20.0, (name, sb)


def test_examples_expected_results():
    """Repodaki örnek veri (examples/, CC BY 4.0) beklenen sonuçları vermeli — herkesin bilgisayarında çalışan test."""
    import pandas as pd
    import batch
    folder = ROOT / "examples" / "PARC_control"
    exp = pd.read_csv(folder / "expected_results_v2.csv").set_index("FITC")
    for it in batch.scan(folder, recursive=False):
        if it.status != "ready":
            continue
        a, cells, bg = batch.measure(it, core.Settings())
        e = exp.loc[it.fitc.name]
        assert it.dapi.name == e.DAPI and len(a.cell_ids) == e.cells_detected, (it.fitc.name, len(a.cell_ids))
        assert int(a.nuclei.max()) == e.nuclei and len(cells) == e.cells_measured_edge_excluded
        assert abs(cells.CTCF.median() - e.CTCF_median) < 1, (cells.CTCF.median(), e.CTCF_median)


def test_exposure_metadata_and_warning():
    """Pozlama süresi EXIF'ten okunur; farklı pozlamalar bir aradaysa uyarı verilir (samples: 0.5 s ve 0.649 s)."""
    import pandas as pd
    import report
    folder = ROOT / "examples" / "PARC_control"
    e1 = core.load_image(str(folder / "Image_11305.jpg"))[1].get("exposure_s")
    e2 = core.load_image(str(folder / "Image_11319.jpg"))[1].get("exposure_s")
    assert e1 == 0.5 and abs(e2 - 0.649) < 1e-6, (e1, e2)
    same = pd.DataFrame({"Group": ["A", "B"], "Image_path": ["x", "y"], "Exposure_s": [0.5, 0.5]})
    mixed = pd.DataFrame({"Group": ["A", "B"], "Image_path": ["x", "y"], "Exposure_s": [0.5, 0.649]})
    assert report.mixed_exposures(same) == "" and "0.649" in report.mixed_exposures(mixed)


def test_quality_control_and_exclusions():
    """QC bayrakları ve toplu ölçümde gerekçeli dışlama (örnek veri: 11305'te kenara değmeyen 26 hücreden 3'ü doymuş)."""
    import batch
    ref = (1000.0, 100.0)
    assert core.qc_flags({"Saturated_px": 2, "Nuclei_in_cell": 1, "Nucleus_area_px": 900, "Nucleus_DAPI_mean": 100}, ref) == ["saturated"]
    assert core.qc_flags({"Saturated_px": 0, "Nuclei_in_cell": 2}, ref) == ["multinucleate"]
    assert core.qc_flags({"Saturated_px": 0, "Nuclei_in_cell": 1, "Nucleus_area_px": 200, "Nucleus_DAPI_mean": 100}, ref) == ["partial_nucleus"]
    assert core.qc_flags({"Saturated_px": 0, "Nuclei_in_cell": 1, "Nucleus_area_px": 400, "Nucleus_DAPI_mean": 180}, ref) == ["pyknotic"]
    assert core.qc_flags({"Saturated_px": 0, "Nuclei_in_cell": 1, "Nucleus_area_px": 900, "Nucleus_DAPI_mean": 110}, ref) == []
    folder = ROOT / "examples" / "PARC_control"
    it = next(i for i in batch.scan(folder, recursive=False) if i.fitc and i.fitc.name == "Image_11305.jpg")
    a, cells, bg, excl = batch.measure_qc(it, core.Settings())
    a2, all_cells, _ = batch.measure(it, core.Settings())
    assert len(cells) + (excl["Reason"] == "saturated").sum() == len(all_cells) == 26
    assert set(excl["Reason"].str.split(";").explode()) <= {"border", "saturated", "no_nucleus", "partial_nucleus",
                                                            "multinucleate", "pyknotic"}
    assert (excl["Exclusion"] == "auto").all() and cells["QC_pass"].all()


def test_nuclear_cytoplasmic():
    """Çekirdek/sitoplazma bölmesi: değerleri bilinen yapay hücre (çekirdek 100, sitoplazma 50, arka plan 10).
    Beklenen N/C = (100−10)/(50−10) = 2.25; halka (0.5 µm = 5 px) iki bölmeye de girmez; toplam CTCF değişmez."""
    yy, xx = np.mgrid[:200, :200]
    r = np.hypot(yy - 100, xx - 100)
    img = np.full((200, 200), 10.0)
    img[r <= 40] = 50.0
    img[r <= 15] = 100.0
    labels = (r <= 40).astype(np.int32)
    nuclei = (r <= 15).astype(np.int32)
    df = core.measure_cells(img, labels, [1], 10.0, 0.1, 255, nuclei, nc_margin_um=0.5)
    row = df.iloc[0]
    assert row["NC_margin_px"] == 5
    assert abs(row["NC_ratio"] - 2.25) < 1e-9, row["NC_ratio"]
    nuc_px, cyto_px = row["Nuc_px"], row["Cyto_px"]
    assert nuc_px < (r <= 15).sum() and cyto_px < ((r <= 40) & (r > 15)).sum()  # halka dışarıda
    assert abs(row["Nuc_fraction"] - nuc_px * 90 / (nuc_px * 90 + cyto_px * 40)) < 1e-9
    whole = ((r <= 40).sum() * 0.01) * (img[r <= 40].mean() - 10)
    assert abs(row["CTCF"] - whole) < 1e-6  # tüm hücre CTCF'si bölmeden etkilenmez
    # halka olmadan (margin 0) bölmeler hücreyi tam paylaşır → Nuc_CTCF + Cyto_CTCF = CTCF
    row0 = core.measure_cells(img, labels, [1], 10.0, 0.1, 255, nuclei, nc_margin_um=0).iloc[0]
    assert abs(row0["Nuc_CTCF"] + row0["Cyto_CTCF"] - row0["CTCF"]) < 1e-6
    assert row["NC_flag"] == ""  # sitoplazma geniş → bayrak yok
    # ince sitoplazma: hücre çekirdeğin hemen dışında biter → bayrak; QC_pass ve tüm hücre CTCF'si etkilenmez
    thin = (r <= 18).astype(np.int32)
    rowt = core.measure_cells(img, thin, [1], 10.0, 0.1, 255, nuclei, nc_margin_um=0.2).iloc[0]
    assert rowt["Cyto_Area"] < 0.2 * rowt["Area"] and rowt["NC_flag"] == "thin_cytoplasm" and rowt["QC_pass"]
    import pandas as pd
    import report
    res = pd.DataFrame({"Group": ["A"] * 4 + ["B"] * 4, "NC_ratio": [2.0, 2.1, 1.9, 9.0, 3.0, 3.1, 2.9, 3.0],
                        "CTCF": [1.0] * 8, "NC_flag": ["", "", "", "thin_cytoplasm", "", "", "", ""]})
    _, data, txt, _ = report.compare(res, "NC_ratio")
    assert len(data[0]) == 3 and 9.0 not in data[0] and "NC_flag" in txt  # bayraklı hücre N/C'den çıktı
    assert len(report.compare(res, "CTCF")[1][0]) == 4  # CTCF analizinde aynı hücre kalır
    # çekirdek yoksa oran tanımsız (NaN), hata vermez
    rowe = core.measure_cells(img, labels, [1], 10.0, 0.1, 255, np.zeros_like(nuclei)).iloc[0]
    assert np.isnan(rowe["NC_ratio"])


def test_protein_panel():
    """Protein paneli: her protein aynı deneydeki kendi kontrolüne oranlanır; log2 kat değişimi için tek örneklem t,
    protein içinde Holm. Kontrolü olmayan deney atlanır. Excel'de Protein_panel sayfaları; özetler proteine göre ayrı."""
    import tempfile
    import pandas as pd
    from scipy import stats as sps
    import batch
    import report
    fcs = {"p53": {"D10": [1.8, 2.0, 2.2], "D50": [2.9, 3.0, 3.3]}, "MDM2": {"D10": [1.4, 1.5, 1.7], "D50": [0.9, 1.1, 1.2]}}
    rows = []
    for prot, base in (("p53", 1000.0), ("MDM2", 50000.0)):
        for e in range(3):
            ctrl = base * (1 + 0.1 * e)  # deneyler arası fark: oranlamayla ortadan kalkmalı
            for v in (0.9, 1.1):  # iki hücre, ortalaması ctrl
                rows.append({"Protein": prot, "Experiment": str(e + 1), "Group": "Kontrol", "CTCF": ctrl * v})
            for g in ("D10", "D50"):
                for v in (0.9, 1.1):
                    rows.append({"Protein": prot, "Experiment": str(e + 1), "Group": g, "CTCF": ctrl * fcs[prot][g][e] * v})
    rows.append({"Protein": "p53", "Experiment": "4", "Group": "D10", "CTCF": 5.0})  # kontrolsüz deney → atlanır
    res = pd.DataFrame(rows)
    fc, s, txt = report.protein_panel(res, "CTCF", "Kontrol")
    for prot in fcs:
        ps = []
        for g in ("D10", "D50"):
            row = s[(s["Protein"] == prot) & (s["Group"] == g)].iloc[0]
            lv = np.log2(fcs[prot][g])
            assert row["n_experiments"] == 3 and abs(row["FC_geomean"] - 2 ** lv.mean()) < 1e-9
            assert abs(row["p"] - sps.ttest_1samp(lv, 0).pvalue) < 1e-12
            assert row["CI95_low"] < row["FC_geomean"] < row["CI95_high"]
            ps.append(row["p"])
        holm = sorted(ps)  # iki test: küçük p × 2, büyük p = max(önceki, kendisi)
        adj = {holm[0]: min(1, 2 * holm[0]), holm[1]: max(min(1, 2 * holm[0]), holm[1])}
        for g, pv in zip(("D10", "D50"), ps):
            assert abs(s[(s["Protein"] == prot) & (s["Group"] == g)].iloc[0]["p_Holm"] - adj[pv]) < 1e-12
    assert len(fc[fc["Experiment"] == "4"]) == 0 and "4" in txt  # atlandığı metinde yazar (dil bağımsız)
    assert set(report.group_summary(res)["Protein"]) == {"p53", "MDM2"}  # proteinler karışmaz
    with tempfile.TemporaryDirectory() as d:
        report.write_excel(Path(d) / "p.xlsx", res.assign(Image="x", Image_path="x"), pd.DataFrame(), "test")
        with pd.ExcelFile(Path(d) / "p.xlsx") as x:
            sheets = x.sheet_names
    assert "Protein_panel" in sheets and "Protein_panel_experiments" in sheets
    f = Path("/v/sec")
    assert batch.protein_of(f / "p53" / "Deney_1" / "Kontrol" / "a.jpg", f) == "p53"
    assert batch.protein_of(f / "Deney_1" / "Kontrol" / "a.jpg", f) == ""


def test_tiff_metadata_calibration():
    """Ölçek çubuğu olmayan TIFF: kalibrasyon dosya meta verisinden (OME / ImageJ); meta verisizse kalibrasyonsuz,
    kullanıcı µm/piksel girebilir. Çubuk varken çubuk önceliklidir; meta veriyle > %3 farkta çelişki işaretlenir."""
    import tempfile
    import tifffile
    img = np.zeros((300, 400), np.uint8)
    img[100:200, 150:250] = 120
    with tempfile.TemporaryDirectory() as d:
        ome, ij, plain = Path(d) / "ome.tif", Path(d) / "ij.tif", Path(d) / "plain.tif"
        tifffile.imwrite(ome, img, ome=True, metadata={"PhysicalSizeX": 0.2, "PhysicalSizeXUnit": "µm",
                                                       "PhysicalSizeY": 0.2, "PhysicalSizeYUnit": "µm"})
        tifffile.imwrite(ij, img, imagej=True, resolution=(1 / 0.3, 1 / 0.3), metadata={"unit": "um"})
        tifffile.imwrite(plain, img, resolution=(72, 72))
        lzw = Path(d) / "lzw.tif"  # LZW sıkıştırmalı TIFF (imagecodecs gerekir; yoksa hiç açılmıyordu)
        tifffile.imwrite(lzw, img, compression="lzw")
        assert (core.load_image(str(lzw))[0] == img).all()
        m_ome, m_ij, m_plain = (core.load_image(str(f))[1] for f in (ome, ij, plain))
        assert abs(m_ome["um_per_px_meta"] - 0.2) < 1e-9 and m_ome["calibration_meta_source"] == "OME"
        assert abs(m_ij["um_per_px_meta"] - 0.3) < 1e-6 and m_ij["calibration_meta_source"] == "ImageJ"
        assert "um_per_px_meta" not in m_plain  # 72 dpi kalibrasyon sayılmaz
        a = core.analyze(*core.load_image(str(ome)))
        assert a.bar_um_source == "metadata" and abs(a.um_per_px - 0.2) < 1e-9 and a.imagej_scale == (1, a.um_per_px)
        a = core.analyze(*core.load_image(str(plain)))
        assert a.um_per_px is None and a.imagej_scale[0] is None
        a = core.analyze(*core.load_image(str(plain)), s=core.Settings(um_per_px=0.15))
        assert a.bar_um_source == "user" and a.um_per_px == 0.15 and a.imagej_scale == (1, 0.15)
    # çubuk varken çubuk kazanır; meta veri %3'ten fazla farklıysa çelişki işaretlenir
    fa, m = core.load_image(str(ROOT / "examples" / "PARC_control" / "Image_11305.jpg"))
    a = core.analyze(fa, dict(m, um_per_px_meta=0.2))
    assert a.bar_um_source == "label" and abs(a.um_per_px - 20 / 137) < 1e-9 and a.calib_conflict == 0.2
    a = core.analyze(fa, dict(m, um_per_px_meta=0.1465))  # %0.35 fark → çelişki yok
    assert a.calib_conflict is None and a.imagej_scale == (137, 20.0)
    bea = Path("/Volumes/KINGSTON/ba deney(PrP)/BeA p53/Image_25019.tif")  # cellSens ham TIFF (varsa)
    if bea.exists():
        a = core.analyze(*core.load_image(str(bea)))
        assert a.bar_um_source == "metadata" and abs(a.um_per_px - 0.1465) < 1e-9
        assert a.meta["exposure_s"] == 5.36 and a.objective[0] == 40


def test_update_version_compare():
    """Güncelleme denetimi: sürüm karşılaştırması (ağ gerektirmez)."""
    import updates
    assert updates.is_newer("v2.2.0", "2.2.0-dev") and updates.is_newer("2.2.1", "2.2.0")
    assert updates.is_newer("2.10.0", "2.9.9") and updates.is_newer("v3.0", "2.99.0")
    assert not updates.is_newer("v2.1.0", "2.2.0-dev") and not updates.is_newer("2.2.0", "2.2.0")


def test_toolbar_fits_small_screen():
    """Araç çubuklarındaki hiçbir düğme 1280 px genişlikte gizlenmemeli (simge + yazıyla 'Fiji ile doğrula'
    taşıp görünmez olmuştu). PySide6 yoksa (yalnız hesaplama ortamı) atlanır."""
    import os
    try:
        from PySide6.QtWidgets import QApplication, QToolBar
    except ImportError:
        raise Skip("PySide6 yok")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import desktop
    import i18n
    import theme
    app = QApplication.instance() or QApplication([])
    theme.set_mode("dark")
    theme.apply(app)
    cur = i18n.language()
    try:
        for lang in ("tr", "en"):
            i18n.set_language(lang)
            desktop.refresh_labels()
            w = desktop.MainWindow()
            w.resize(1280, 800)
            w.show()
            app.processEvents()
            hidden = [a.iconText() for tb in w.findChildren(QToolBar) for a in tb.actions()
                      if a.text() and not tb.widgetForAction(a).isVisible()]
            w.close()
            assert not hidden, (lang, hidden)
    finally:
        i18n.set_language(cur)


def test_id_ranges():
    """Seçili hücre numaralarının aralığa toplanması."""
    import desktop
    f = desktop.id_ranges
    assert f([]) == ""
    assert f([5]) == "5"
    assert f([1, 2, 3]) == "1–3"
    assert f([1, 2, 3, 7, 12, 13]) == "1–3, 7, 12–13"
    assert f([3, 1, 2]) == "1–3"                      # sıra önemsiz
    assert f([2, 2, 3]) == "2–3"                      # yinelenen eleniyor
    assert f({1, 2}) == "1–2"                         # küme de kabul
    assert f([1, 3, 5]) == "1, 3, 5"                  # ardışık olmayan toplanmaz
    assert f(range(1, 48)) == "1–47"                  # tümü seçili → tek aralık
    assert f([10, 11, 13]) == "10–11, 13"             # iki elemanlı aralık da tire ile
    assert len(f(range(1, 101))) < 10                 # 100 hücre tek aralığa iner


if __name__ == "__main__":
    passed, skipped = 0, []
    tests = [f for name, f in list(globals().items()) if name.startswith("test_") and callable(f)]  # tanım sırası
    for fn in tests:
        try:
            fn()
            passed += 1
        except Skip as e:
            skipped.append(f"{fn.__name__} ({e})")
    for s in skipped:
        print(f"  atlandı: {s}")
    print(f"✅ {passed} test geçti" + (f", {len(skipped)} atlandı (yayımlanmamış örnek görüntüler yok)." if skipped else
          ": hesaplamalar Fiji ile doğrulanmış değerlerle aynı."))
