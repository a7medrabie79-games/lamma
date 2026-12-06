// Pull fixtures and results into Supabase.
// Three feeds, one owner per competition:
//   openligadb    - Premier League, Bundesliga, Champions League (ODbL 1.0, no key)
//   thesportsdb   - Egypt, Saudi, La Liga, Serie A, Ligue 1, Primeira Liga (free test key)
// A feed never writes a competition it does not own, so the same match cannot
// arrive twice. TheSportsDB refuses bursts: each run handles a few leagues and
// remembers where it stopped. A refusal is skipped, never fatal, and never
// overwrites cached rows.
const SUPA = process.env.SUPA_URL;
const KEY = process.env.SUPA_KEY;
const TOKEN = process.env.SYNC_TOKEN;
const PER_RUN = Number(process.env.LEAGUES_PER_RUN || 4);
const API = 'https://www.thesportsdb.com/api/v1/json/123';
const OL = 'https://api.openligadb.de/getmatchdata';
const OL_SEASON = process.env.OL_SEASON || '2026';

// OpenLigaDB owns these. Data: Open Database License (ODbL) 1.0.
const OL_LEAGUES = [
  ['pl', 'English Premier League'],
  ['bl1', 'German Bundesliga'],
  ['ucl', 'UEFA Champions League'],
];

// TheSportsDB owns these.
const LEAGUES = [
  [4829, 'Egyptian Premier League'],
  [4668, 'Saudi-Arabian Pro League'],
  [4335, 'Spanish La Liga'],
  [4332, 'Italian Serie A'],
  [4334, 'French Ligue 1'],
  [4344, 'Portuguese Primeira Liga'],
  [4339, 'Turkish Super Lig'],
];

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const iso = (t) => (!t ? null : t.endsWith('Z') || t.includes('+') ? t : t + 'Z');

async function rpc(fn, body) {
  const r = await fetch(`${SUPA}/rest/v1/rpc/${fn}`, {
    method: 'POST',
    headers: { apikey: KEY, Authorization: `Bearer ${KEY}`, 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(`${fn} HTTP ${r.status} ${(await r.text()).slice(0, 200)}`);
  return r.json();
}

async function get(url, headers) {
  for (let i = 0; i < 3; i++) {
    try {
      const r = await fetch(url, headers ? { headers } : undefined);
      if (r.status === 429 || r.status >= 500) { await sleep(20000); continue; }
      if (!r.ok) return null;
      return await r.json();
    } catch { await sleep(15000); }
  }
  return null;
}

function olScore(m) {
  const rs = m.matchResults || [];
  const fin = rs.filter((x) => x.resultTypeID === 2).pop() || rs[rs.length - 1];
  if (!fin) return [null, null];
  return [fin.resultTeamAGoals ?? null, fin.resultTeamBGoals ?? null];
}

async function openligadb() {
  const rows = [], log = [];
  for (const [sc, name] of OL_LEAGUES) {
    const data = await get(`${OL}/${sc}/${OL_SEASON}`);
    if (!Array.isArray(data) || !data.length) { log.push(`OL ${name}: skipped (no data)`); await sleep(3000); continue; }
    let n = 0;
    for (const m of data) {
      if (!m.matchID || !m.matchDateTimeUTC) continue;
      const h = m.team1 && m.team1.teamName, a = m.team2 && m.team2.teamName;
      if (!h || !a) continue;
      const fin = m.matchIsFinished === true;
      const [hs, as] = fin ? olScore(m) : [null, null];
      rows.push({
        ext_id: 'ol:' + m.matchID, home: h, away: a, comp: name,
        kickoff: iso(m.matchDateTimeUTC), status: fin ? 'finished' : 'scheduled',
        hs, as,
      });
      n++;
    }
    log.push(`OL ${name}: ${n}`);
    await sleep(3000);
  }
  if (rows.length) log.push(`OL written: ${JSON.stringify(await rpc('sync_fixtures', { p_token: TOKEN, p_rows: rows, p_feed: 'openligadb' }))}`);
  else log.push('OL written: nothing (no rows this run)');
  return log;
}

async function sportsdb() {
  const start = Number(await rpc('sync_cursor', { p_token: TOKEN })) || 0;
  let idx = start, tried = 0, refused = 0;
  const rows = [], log = [];

  while (tried < PER_RUN && refused < 2) {
    const [id, name] = LEAGUES[idx % LEAGUES.length];
    for (const kind of ['next', 'past']) {
      const data = await get(`${API}/events${kind}league.php?id=${id}`);
      if (!data) { log.push(`TSDB ${name} ${kind}: skipped (no response)`); refused++; }
      else if (!(data.events || []).length) { log.push(`TSDB ${name} ${kind}: empty`); }
      else {
        let n = 0;
        for (const e of data.events) {
          if (!e.idEvent || !e.strHomeTeam || !e.strAwayTeam || !e.strTimestamp) continue;
          rows.push({
            ext_id: e.idEvent, home: e.strHomeTeam, away: e.strAwayTeam,
            comp: e.strLeague || name, kickoff: iso(e.strTimestamp),
            status: kind === 'past' ? 'finished' : 'scheduled',
            hs: kind === 'past' ? e.intHomeScore || null : null,
            as: kind === 'past' ? e.intAwayScore || null : null,
          });
          n++;
        }
        log.push(`TSDB ${name} ${kind}: ${n}`);
      }
      await sleep(12000);
    }
    idx++; tried++;
  }

  await rpc('sync_cursor', { p_token: TOKEN, p_next: idx % LEAGUES.length });
  if (rows.length) log.push(`TSDB written: ${JSON.stringify(await rpc('sync_fixtures', { p_token: TOKEN, p_rows: rows, p_feed: 'thesportsdb' }))}`);
  else log.push('TSDB written: nothing (no rows this run)');
  log.push(`TSDB cursor: ${start} -> ${idx % LEAGUES.length}`);
  return log;
}

async function main() {
  const log = [];
  try { log.push(...await openligadb()); } catch (e) { log.push('OL failed: ' + e.message); }
  try { log.push(...await sportsdb()); } catch (e) { log.push('TSDB failed: ' + e.message); }
  console.log(log.join('\n'));
}

main().catch((e) => { console.error('sync failed:', e.message); process.exit(1); });
