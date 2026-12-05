import ExcelJS from 'exceljs';
import { PT, render, dataUrl, gridLayout, signatureTable, titleCase } from './pdf.js';
import { thumb } from '../images.js';
import { readPhoto } from '../storage.js';
import { NAMA_BULAN_ID, longDateEn } from '../time.js';

const basename = (v) => String(v ?? '').split('/').pop();

const infoRows = (user, nip, bulan) => [
  ['PERIODE', `BULAN ${String(NAMA_BULAN_ID[bulan - 1] ?? bulan).toUpperCase()}`],
  ['Nama Penyuluh', String(user.nama ?? '-').toUpperCase()],
  ['NIP', nip],
  ['Wilayah Kerja', `Desa ${user.desa ?? '-'}`],
  ['Provinsi', user.provinsi ?? '-'],
  ['Kabupaten', user.kabupaten ?? '-'],
  ['Kecamatan', user.kecamatan ?? '-'],
  ['BPP', user.instansi ?? '-'],
];

// Footer date keeps the Python quirk: kabupaten.title() + English '%d %B %Y'.
const printedDate = (user, now) => `${titleCase(user.kabupaten ?? '-')}, ${longDateEn(now)}`;

/** Fetch each evidence photo once: { [url]: Buffer|null } */
async function loadEvidence(rows) {
  const urls = [...new Set(rows.flatMap((r) => [r.evidence_like_path, r.evidence_comment_path, r.evidence_share_path]).filter(Boolean))];
  const bufs = await Promise.all(urls.map(readPhoto));
  return Object.fromEntries(urls.map((u, i) => [u, bufs[i]]));
}

/** A4 LCS PDF, port of lcs_download_report. */
export async function lcsPdf({ user, nip, rows, bulan, tahun, now }) {
  const ev = await loadEvidence(rows);
  const [pageW] = PT.a4;
  const margin = pageW * 0.05;
  const docW = pageW - 2 * margin;

  // ReportLab let an 80pt image overflow its 79pt cell; pdfmake would shrink it, so cap the width at the cell.
  const imgW = Math.min(80, docW * 0.17 - 12);
  const imgCell = async (url) => {
    const buf = url && ev[url];
    if (!buf) return { text: '-', fontSize: 9, alignment: 'center' };
    try { return { image: dataUrl(await thumb(buf, 400, 'jpeg', 60)), width: imgW, height: 80, alignment: 'center' }; }
    catch { return { text: '-', fontSize: 9, alignment: 'center' }; }
  };
  const th = (text) => ({ text, bold: true, fontSize: 9, fillColor: '#d9d9d9', alignment: 'left' });

  const body = [[th('No'), th('Judul Kontent'), th('Tanggal'), th('LIKE'), th('COMMENT'), th('SHARE')]];
  for (const [i, r] of rows.entries()) {
    body.push([
      { text: String(i + 1), fontSize: 9, alignment: 'center' },
      { text: r.content_title || '-', fontSize: 8 },
      { text: String(r.timestamp).split(' ')[0], fontSize: 9, alignment: 'center', noWrap: true },
      await imgCell(r.evidence_like_path), await imgCell(r.evidence_comment_path), await imgCell(r.evidence_share_path),
    ]);
  }

  return render({
    pageSize: 'A4',
    pageMargins: [margin, 25, margin, 25],
    content: [
      { text: `LAPORAN PENDERASAN INFORMASI DAN PEMBANGUNAN PERTANIAN\nPENYULUH PERTANIAN TAHUN ${tahun}`, bold: true, fontSize: 12, alignment: 'center', margin: [0, 0, 0, 13] },
      {
        table: { widths: [90 - 12, 15 - 12, docW - 125 - 12], body: infoRows(user, nip, bulan).map(([k, v]) => [{ text: k, bold: true }, ':', String(v)]) },
        layout: gridLayout(6, 2, false), fontSize: 10,
      },
      { text: '', margin: [0, 7, 0, 8] },
      { table: { headerRows: 1, widths: [0.05, 0.32, 0.10, 0.17, 0.17, 0.17].map((w) => docW * w - 12), body }, layout: gridLayout(6, 4) },
      { text: printedDate(user, now), fontSize: 10, alignment: 'right', margin: [0, 20, 0, 20] },
      signatureTable({ width: docW - 36, nama: user.nama, nip, fontSize: 9, pad: 4, mengetahuiSpan: 3 }),
    ],
  });
}

/** LCS Excel, port of lcs_download_excel. */
export async function lcsExcel({ user, nip, rows, bulan, tahun, now }) {
  const ev = await loadEvidence(rows);
  const wb = new ExcelJS.Workbook();
  const ws = wb.addWorksheet('Laporan LCS');
  const thin = { style: 'thin' };
  const border = { top: thin, left: thin, bottom: thin, right: thin };
  const center = { horizontal: 'center', vertical: 'middle', wrapText: true };
  const left = { horizontal: 'left', vertical: 'middle', wrapText: true };
  const COLS = ['A', 'B', 'C', 'D', 'E', 'F'];

  let r = 1;
  ws.mergeCells(`A${r}:F${r}`);
  Object.assign(ws.getCell(`A${r}`), { value: 'LAPORAN PENDERASAN INFORMASI DAN PEMBANGUNAN PERTANIAN', font: { bold: true, size: 14 }, alignment: center });
  r += 1;
  ws.mergeCells(`A${r}:F${r}`);
  Object.assign(ws.getCell(`A${r}`), { value: `PENYULUH PERTANIAN TAHUN ${tahun}`, font: { bold: true, size: 12 }, alignment: center });
  r += 2;

  for (const [label, value] of infoRows(user, nip, bulan)) {
    Object.assign(ws.getCell(`A${r}`), { value: label, font: { bold: true }, alignment: left });
    Object.assign(ws.getCell(`B${r}`), { value: ':', alignment: left });
    Object.assign(ws.getCell(`C${r}`), { value, alignment: left });
    ws.mergeCells(`C${r}:F${r}`);
    r += 1;
  }
  r += 1;

  ['No', 'Judul Kontent', 'Tanggal', 'LIKE', 'COMMENT', 'SHARE'].forEach((h, i) => {
    Object.assign(ws.getCell(`${COLS[i]}${r}`), {
      value: h, font: { bold: true }, alignment: center, border,
      fill: { type: 'pattern', pattern: 'solid', fgColor: { argb: 'FFD9D9D9' } },
    });
  });
  r += 1;

  for (const [i, row] of rows.entries()) {
    const set = (col, value, alignment) => Object.assign(ws.getCell(`${col}${r}`), { value, alignment, border, font: { size: 10 } });
    set('A', i + 1, center);
    set('B', row.content_title || '-', left);
    set('C', row.timestamp ? String(row.timestamp).split(' ')[0] : '-', center);
    for (const [col, url] of [[3, row.evidence_like_path], [4, row.evidence_comment_path], [5, row.evidence_share_path]]) {
      const buf = url && ev[url];
      let value = url ? basename(url) : '-';
      if (buf) {
        try {
          // JPEG, not PNG as before: PNG thumbnails pushed a month's file past Vercel's 4.5 MB response limit.
          const jpeg = await thumb(buf, 400, 'jpeg', 85);
          const id = wb.addImage({ buffer: jpeg, extension: 'jpeg' });
          // Old anchor offset was 95000 EMU (~10 px) into a ~145 px wide, 140 px tall cell ≈ 0.07 of each.
          ws.addImage(id, { tl: { col: col + 0.07, row: r - 1 + 0.07 }, ext: { width: 120, height: 120 }, editAs: 'oneCell' });
          value = '';
        } catch { /* keep file name */ }
      }
      set(COLS[col], value, center);
    }
    ws.getRow(r).height = 105;
    r += 1;
  }

  [6, 50, 14, 20, 20, 20].forEach((w, i) => { ws.getColumn(i + 1).width = w; });
  r += 1;

  ws.mergeCells(`D${r}:F${r}`);
  Object.assign(ws.getCell(`D${r}`), { value: printedDate(user, now), alignment: { horizontal: 'right', vertical: 'middle' } });
  r += 2;

  ws.mergeCells(`A${r}:C${r}`);
  Object.assign(ws.getCell(`A${r}`), { value: 'Mengetahui', font: { bold: true }, alignment: center });
  r += 1;
  const sigRow = (vals, font) => {
    vals.forEach((v, i) => Object.assign(ws.getCell(`${COLS[i]}${r}`), { value: v, alignment: center, ...(font ? { font } : {}) }));
    ws.mergeCells(`D${r}:F${r}`);
    r += 1;
  };
  sigRow(['KELSI Prov. Sulawesi Barat', 'KATIMKER Kab. Polewali Mandar', 'Penyuluh Pertanian']);
  r += 3;
  sigRow(['SAFARUDDIN, SP', 'A. MUKMIN, SP', String(user.nama ?? '-').toUpperCase()], { bold: true, underline: 'single' });
  sigRow(['NIP. 197504292014021002', 'NIP. 197501022007011010', `NIP. ${nip}`]);

  return Buffer.from(await wb.xlsx.writeBuffer());
}
