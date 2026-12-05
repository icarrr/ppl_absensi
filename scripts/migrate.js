// Applies db/schema.sql (idempotent). Usage: npm run db:migrate
import fs from 'node:fs';
import { Pool } from '@neondatabase/serverless';

const pool = new Pool({ connectionString: process.env.DATABASE_URL });
await pool.query(fs.readFileSync(new URL('../db/schema.sql', import.meta.url), 'utf8'));
await pool.end();
console.log('Schema applied');
