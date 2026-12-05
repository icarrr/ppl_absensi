import { createApp } from './app.js';

const port = Number(process.env.PORT) || 5151;
createApp().listen(port, () => console.log(`PPL Absensi on http://localhost:${port}`));
