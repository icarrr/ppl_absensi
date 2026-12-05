// Seeds default users when the table is empty (random passwords printed once);
// otherwise re-hashes any plain-text passwords. Usage: npm run db:seed
import crypto from 'node:crypto';
import { sql } from '../src/db.js';
import { hashPassword, isHashed } from '../src/auth.js';

const SEED_USERS = [
  { username: 'afriani', nama: 'Afriani SP', nip: '23131231313131231', instansi: 'BPP Mapilli', desa: 'Ugibaru', kecamatan: 'Mapilli', kabupaten: 'Polewali Mandar', provinsi: 'Sulawesi Barat', role: 'user' },
  { username: 'icar', nama: 'Faizar Septiawan', nip: '4234213123143243', instansi: 'BPP Sambalu', desa: 'Samoneng', kecamatan: 'Somba', kabupaten: 'Venezuela', provinsi: 'Sleman', role: 'admin' },
];

const [{ count }] = await sql`SELECT count(*)::int AS count FROM users`;
if (count === 0) {
  for (const u of SEED_USERS) {
    const password = crypto.randomBytes(12).toString('base64url');
    await sql`INSERT INTO users (username, password, nama, nip, instansi, desa, kecamatan, kabupaten, provinsi, role)
              VALUES (${u.username}, ${hashPassword(password)}, ${u.nama}, ${u.nip}, ${u.instansi}, ${u.desa}, ${u.kecamatan}, ${u.kabupaten}, ${u.provinsi}, ${u.role})`;
    console.log(`Seeded user '${u.username}' password: ${password}`);
  }
} else {
  for (const { id, password } of await sql`SELECT id, password FROM users`) {
    if (!isHashed(password)) {
      await sql`UPDATE users SET password = ${hashPassword(password)} WHERE id = ${id}`;
      console.log(`Migrated user ${id} to hashed password`);
    }
  }
}
