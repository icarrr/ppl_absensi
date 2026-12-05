import multer from 'multer';

// Memory storage: files go straight to image processing / Blob. Vercel caps request bodies at 4.5 MB anyway.
export const upload = multer({ storage: multer.memoryStorage(), limits: { fileSize: 10 * 1024 * 1024, files: 3 } });
