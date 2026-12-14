// node --test tests/test_cloud_web.cjs — pure snapshot allowlist, no browser or network
const {test} = require('node:test');
const assert = require('node:assert/strict');
const {summarize} = require('../web/cloud.js');
const data = require('../jccdata/gamedata.json');
const comps = require('../jccdata/comps.json').comps;
const byName = rows => Object.fromEntries(rows.map(x => [x.name,x]));
function makeGame() {
  return {
    rosterByName:byName(data.heroes), itemByName:byName(data.items), hexByName:byName(data.hexes),
    equipped:{}, parts:{}, finished:{}, seenOnly:{}, comps, stats:{meta:data.meta},
  };
}
test('No gameplay data yields no request body, not even patch metadata', () => {
  assert.equal(summarize(makeGame(),{streak:0},{},null), '');
});
test('Whitelisted game data only, even when untrusted fields contain a credential, link, screenshot or private message', () => {
  const game=makeGame(), secret='PRIVATE_FIXTURE', h=comps[0].heroes[0].name, it=data.items[0].name;
  const bad='https://example.invalid/'+secret;
  Object.assign(game, {
    lastOcr:{boxes:[{text:secret}],username:secret}, lastImage:'data:image/png;base64,'+secret,
    account:secret, ledgerLog:[{text:secret}], shopNow:[h, bad, h], boardNow:{names:[h,bad],sure:[bad]},
    parts:{[it]:1,[bad]:4}, finished:{[bad]:1}, equipped:{[h]:[it,bad]}, seenOnly:{[h]:true},
    manualHexes:[data.hexes[0].name,secret], ocrHexes:[bad], adv:true,
    advRes:{im:{board:{names:[h,bad]},list:[{name:secret}]},cards:[{name:secret,verdict:'buy'}],
      plan:{give:[{hero:h,item:it},{hero:h,item:bad},{hero:secret,item:it}]}}
  });
  const summary=summarize(game,{stage:bad,gold:0,level:6,hp:9999,xp:secret,streak:-3},{[h]:3,[bad]:1},comps[0]);
  assert.doesNotMatch(summary,/PRIVATE_FIXTURE|base64|https:|9999|聊天/);
  assert.ok(summary.includes('0 金') && summary.includes('6 级') && summary.includes('连败 3–4'));
  assert.ok(summary.includes('候选海克斯') && summary.includes('目标阵容') && summary.includes('本地建议配装'));
  assert.ok(summary.includes('星级和张数未知') && summary.includes('可能在场') && !summary.includes('共3张'));
  assert.ok(summary.length<=8000);
});
test('Known counts and stage, not stale advisor when the old board is cleared',()=>{
  const game=makeGame(), h=comps[0].heroes[0].name;
  const fields={stage:'3-2',gold:49,hp:52,xp:12,xpNeed:36,level:6};
  const s=summarize(game,fields,{[h]:3},null);
  assert.ok(s.includes('3-2') && s.includes('49 金') && s.includes('经验 12/36') && s.includes(h+'（2星，共3张）'));
  game.adv=true;game.advRes={im:{list:[{name:h}]}};
  assert.ok(!summarize(game,fields,{},null).includes(h));
});
