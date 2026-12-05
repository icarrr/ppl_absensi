import pdfmake from 'pdfmake';

// Standard PDF fonts (same Helvetica family ReportLab used); no font files, no network or disk access.
const HELVETICA = { normal: 'Helvetica', bold: 'Helvetica-Bold', italics: 'Helvetica-Oblique', bolditalics: 'Helvetica-BoldOblique' };
const STANDARD_FONTS = new Set(Object.values(HELVETICA));
pdfmake.setFonts({ Helvetica: HELVETICA });
pdfmake.setUrlAccessPolicy(() => false);
// Built-in font names go through the local-file check; allow only those.
pdfmake.setLocalAccessPolicy((p) => STANDARD_FONTS.has(p));

export const PT = { legalLandscape: [1008, 612], a4: [595.28, 841.89] };

export const render = (doc) => pdfmake.createPdf({ defaultStyle: { font: 'Helvetica' }, ...doc }).getBuffer();

export const dataUrl = (jpeg) => `data:image/jpeg;base64,${Buffer.from(jpeg).toString('base64')}`;

/** ReportLab Table look: 0.5pt black grid, configurable padding. */
export const gridLayout = (padX = 6, padY = 3, grid = true) => ({
  hLineWidth: () => (grid ? 0.5 : 0), vLineWidth: () => (grid ? 0.5 : 0),
  paddingLeft: () => padX, paddingRight: () => padX, paddingTop: () => padY, paddingBottom: () => padY,
});

/** Python str.title() */
export const titleCase = (s) => String(s ?? '').toLowerCase().replace(/(^|[^a-zA-Z])([a-z])/g, (_, p, c) => p + c.toUpperCase());

/** Signature block shared by both PDFs. mengetahuiSpan: 2 (absensi) or 3 (LCS). */
export function signatureTable({ width, nama, nip, fontSize, pad, mengetahuiSpan }) {
  const c = (text, extra = {}) => ({ text, alignment: 'center', fontSize, ...extra });
  const first = [{ ...c('Mengetahui', { bold: true }), colSpan: mengetahuiSpan }, {}, mengetahuiSpan === 3 ? {} : c('')];
  return {
    table: {
      widths: [width / 3, width / 3, width / 3],
      body: [
        first,
        [c('KELSI Prov. Sulawesi Barat'), c('KATIMKER Kab. Polewali Mandar'), c('Penyuluh Pertanian')],
        [c(' '), c(' '), c(' ')], [c(' '), c(' '), c(' ')], [c(' '), c(' '), c(' ')],
        [c('SAFARUDDIN, SP', { bold: true, decoration: 'underline' }), c('A. MUKMIN, SP', { bold: true, decoration: 'underline' }),
          c(String(nama ?? '-').toUpperCase(), { bold: true, decoration: 'underline' })],
        [c('NIP. 197504292014021002'), c('NIP. 197501022007011010'), c(`NIP. ${nip ?? '-'}`)],
      ],
    },
    layout: gridLayout(6, pad, false),
  };
}
