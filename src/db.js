import { neon, types } from '@neondatabase/serverless';

// Keep `timestamp` (1114) as the raw 'YYYY-MM-DD HH:MM:SS' WITA string, like the old SQLite TEXT column.
types.setTypeParser(1114, (v) => v);

export const sql = neon(process.env.DATABASE_URL ?? '');
