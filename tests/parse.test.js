import { test } from 'node:test';
import assert from 'node:assert/strict';
import { waktuAbsen, extractStatusAbsen, extractKoordinat, normLcsDate } from '../src/parse.js';

test('waktuAbsen boundaries', () => {
  assert.equal(waktuAbsen(5), 'datang');
  assert.equal(waktuAbsen(6), 'datang');
  assert.equal(waktuAbsen(11), 'datang');
  assert.equal(waktuAbsen(12), 'datang');
  assert.equal(waktuAbsen(13), 'pulang');
  assert.equal(waktuAbsen(19), 'pulang');
  assert.equal(waktuAbsen(20), 'datang');
});

test('extractStatusAbsen', () => {
  assert.equal(extractStatusAbsen('a\nStatus: Pulang\nb'), 'pulang');
  assert.equal(extractStatusAbsen('nothing'), '-');
  assert.equal(extractStatusAbsen(null), '-');
});

test('extractKoordinat both formats (outputs match Python)', () => {
  assert.equal(extractKoordinat('05 Dec\n-5.5476°, 120.1759°'), '-5.5476, 120.1759');
  assert.equal(extractKoordinat('-3,4001S, +119,1969E'), '-3.4001, 119.1969');
  assert.equal(extractKoordinat('-3.400123S, 119.196912E'), '-3.400123, 119.196912');
  assert.equal(extractKoordinat('3N, 119W'), '3.0, -119.0');
  assert.equal(extractKoordinat('no coords'), '-');
});

test('normLcsDate', () => {
  assert.equal(normLcsDate('05-12-2026'), '2026-12-05');
  assert.equal(normLcsDate('5-6-2026'), '2026-06-05');
  assert.equal(normLcsDate('2026-12-05'), '2026-12-05');
  assert.equal(normLcsDate('31-02-2026'), '31-02-2026');
  assert.equal(normLcsDate(null), '');
});
