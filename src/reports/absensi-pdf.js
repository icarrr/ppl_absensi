import { PT, render, dataUrl, gridLayout, signatureTable } from './pdf.js';
import { thumb } from '../images.js';
import { readPhoto } from '../storage.js';
import { extractStatusAbsen, extractKoordinat, extractTanggal, extractWaktu } from '../parse.js';
import { NAMA_BULAN_ID, NAMA_HARI_ID, parseWall } from '../time.js';

const URAIAN = ['Absen datang', 'Apel Pagi', 'Diseminasi lap.epuslus LTT', 'Diseminasi imformasi pertanian LCS', 'Diseminasi informasi penyuluhan pertanian di poktan.'];
const HASIL = ['Absen Pulang', 'Telah melakukan apel pagi', 'Telah melakukan pelaporan epusluh LTT', 'Telah melakukan pelaporan diseminasi LCS', 'Terlaksananya diseminasi informasi penyuluhan pertanian di poktan'];
const bullets = (items) => items.map((s) => `• ${s}`).join('\n');

async function photoCell(url) {
  const buf = await readPhoto(url);
  if (!buf) return null;
  try { return dataUrl(await thumb(buf, 300, 'jpeg', 45)); } catch { return null; }
}

/** Monthly attendance PDF (landscape legal), port of export_absensi_bulanan. rows: {timestamp, foto_path, watermark_text} ASC. */
export async function absensiPdf({ user, rows, bulan, tahun, now }) {
  const empty = () => ({ waktu: '-', koordinat: '-', foto: null });
  const days = new Map();
  const photos = await Promise.all(rows.map((r) => photoCell(r.foto_path)));
  rows.forEach((r, i) => {
    const tanggal = extractTanggal(r.timestamp);
    if (!days.has(tanggal)) days.set(tanggal, { datang: empty(), pulang: empty() });
    const status = extractStatusAbsen(r.watermark_text);
    // ReportLab Paragraph collapses '\n' to a space, so the old ",\n" rendered as ", ".
    const slot = { waktu: extractWaktu(r.timestamp), koordinat: extractKoordinat(r.watermark_text), foto: photos[i] };
    if (status.includes('datang')) days.get(tanggal).datang = slot; // last record of the day wins, as before
    else if (status.includes('pulang')) days.get(tanggal).pulang = slot;
  });

  const [pageW] = PT.legalLandscape;
  const margin = pageW * 0.02;
  const tableW = pageW * 0.96;
  const ratios = [0.03, 0.08, 0.12, 0.045, 0.09, 0.135, 0.07, 0.045, 0.09, 0.135, 0.07];
  // pdfmake widths exclude cell padding (ReportLab's include it): subtract 2×6pt.
  const widths = ratios.map((r) => tableW * r - 12);

  const p = (text) => ({ text: String(text), fontSize: 9, lineHeight: 12 / 9 / 1.15, alignment: 'center' });
  const img = (src) => (src ? { image: src, width: 50, height: 50, alignment: 'center' } : p('-'));
  const head = (text, extra = {}) => ({ text, fontSize: 10, alignment: 'center', fillColor: '#d3d3d3', ...extra });

  const body = [
    [head('No', { rowSpan: 2 }), head('Tanggal', { rowSpan: 2 }), head('Nama', { rowSpan: 2 }),
      head('Absen Datang', { colSpan: 4 }), {}, {}, {}, head('Absen Pulang', { colSpan: 4 }), {}, {}, {}],
    [{}, {}, {}, head('Waktu'), head('Koordinat'), head('Uraian Kegiatan'), head('Foto'),
      head('Waktu'), head('Koordinat'), head('Hasil Kegiatan'), head('Foto')],
  ];

  [...days.keys()].sort().forEach((tanggal, i) => {
    const d = days.get(tanggal);
    const wd = parseWall(tanggal).weekday; // 0 = Sunday
    const kamis = wd === 4;
    const instansi = user.instansi ?? '-';
    const uraian = bullets(kamis ? [...URAIAN, `Diskusi rutin di ${instansi}`] : URAIAN);
    const hasil = bullets(kamis ? [...HASIL, `Mengikuti diskusi rutin di ${instansi}`] : HASIL);
    body.push([
      p(i + 1), p(`${NAMA_HARI_ID[wd]}, ${tanggal}`), p(user.nama),
      p(d.datang.waktu), p(d.datang.koordinat), p(d.datang.waktu !== '-' ? uraian : '-'), img(d.datang.foto),
      p(d.pulang.waktu), p(d.pulang.koordinat), p(d.pulang.waktu !== '-' ? hasil : '-'), img(d.pulang.foto),
    ]);
  });

  const sub = (label, value) => ({ text: [{ text: label, bold: true }, `: ${value}`], fontSize: 12, margin: [margin + pageW * 0.02, 0, 0, 0] });
  const plain = (text) => ({ text, fontSize: 12, margin: [margin + pageW * 0.02, 0, 0, 0] });

  return render({
    pageSize: 'LEGAL',
    pageOrientation: 'landscape',
    pageMargins: [margin, 20, margin, 20],
    content: [
      { text: `ABSEN MANUAL PENYULUH PERTANIAN TAHUN ${tahun}`, fontSize: 16, alignment: 'center', margin: [0, 0, 0, 2] },
      sub('Bulan', NAMA_BULAN_ID[bulan - 1] ?? bulan),
      sub('Nama Penyuluh', user.nama),
      sub('Wilayah Binaan', user.desa),
      plain(`- Provinsi: ${user.provinsi}`),
      plain(`- Kabupaten: ${user.kabupaten}`),
      plain(`- Kecamatan: ${user.kecamatan}`),
      plain(`- BPP: ${user.instansi ?? '-'}`),
      { text: '', margin: [0, 5, 0, 5] },
      // Ratios sum to 0.91 of the frame, and ReportLab centred the table: pad both sides.
      { columns: [{ width: '*', text: '' }, { width: 'auto', table: { headerRows: 2, widths, body }, layout: gridLayout(6, 3) }, { width: '*', text: '' }] },
      { text: `${String(user.kecamatan ?? '').toUpperCase()}, ${now.day} ${NAMA_BULAN_ID[now.month - 1]} ${now.year}`,
        fontSize: 10, alignment: 'right', margin: [0, 20, pageW * 0.10, 10] },
      signatureTable({ width: tableW - 36, nama: user.nama, nip: user.nip ?? '-', fontSize: 10, pad: 6, mengetahuiSpan: 2 }),
    ],
  });
}
