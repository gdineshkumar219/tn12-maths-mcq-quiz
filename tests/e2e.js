// End-to-end checks with headless Microsoft Edge.
// Setup: npm i playwright-core (in a temp folder) and set NODE_PATH to its node_modules. Run: node tests/e2e.js
const { chromium } = require('playwright-core');
const path = require('path');
const URL = 'file:///' + path.resolve(__dirname, '..', 'index.html').replace(/\\/g, '/');
const SHOTS = process.env.SHOTS || '.';

(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
  const out = [];
  const check = (name, ok, info) => out.push((ok ? 'PASS ' : 'FAIL ') + name + (ok || info === undefined ? '' : ' — ' + info));
  const go = async h => { await page.goto(URL + h); await page.waitForTimeout(200); };
  const currentAnswer = () => page.evaluate(() => {
    const t = document.querySelector('.src').textContent;
    return TNQuiz.ALL.find(x => t.includes('Exercise ' + x.ch.exercise + ' · Q' + x.n + ' ')).answer;
  });

  await go('#home');
  const total = await page.evaluate(() => TNQuiz.ALL.length);
  check('250 questions loaded', total === 250, total);
  check('12 chapter cards', (await page.locator('.ch-card').count()) === 12);

  const bad = await page.evaluate(async () => {
    const fails = [];
    await Promise.all(TNQuiz.ALL.map(q => new Promise(res => {
      const im = new Image();
      im.onload = () => { if (im.naturalWidth < 100) fails.push(q.id); res(); };
      im.onerror = () => { fails.push(q.id + ' missing'); res(); };
      im.src = q.img;
    })));
    TNQuiz.ALL.forEach(q => { if (![1, 2, 3, 4].includes(q.answer)) fails.push(q.id + ' answer ' + q.answer); });
    return fails;
  });
  check('all images load, all answers are 1–4', bad.length === 0, bad.join(','));

  // Practice: answering with the key is accepted for every question of every chapter.
  const rejected = [];
  for (let ch = 1; ch <= 12; ch++) {
    await go('#practice/' + ch);
    const n = await page.locator('.pal').count();
    for (let k = 0; k < n; k++) {
      await page.click('.opt[data-o="' + (await currentAnswer()) + '"]');
      if (!(await page.textContent('.feedback')).includes('Correct')) rejected.push(ch + ':' + (k + 1));
      if (k < n - 1) await page.click('[data-a=next]');
    }
  }
  check('practice accepts the key for all 250 questions', rejected.length === 0, rejected.join(','));
  check('progress shows 250 attempted', (await page.textContent('#progress')).includes('250/250'));

  // Wrong answer → hint → retry; show answer; keyboard; bookmark; mistakes.
  await go('#practice/2');
  const a = await currentAnswer();
  const wrongOpt = a === 1 ? 2 : 1;
  await page.click('.opt[data-o="' + wrongOpt + '"]');
  check('wrong answer feedback', (await page.textContent('.feedback')).includes('Not correct'));
  check('wrong option disabled', await page.locator('.opt[data-o="' + wrongOpt + '"]').isDisabled());
  await page.click('.opt[data-o="' + a + '"]');
  check('retry then correct', (await page.textContent('.feedback')).includes('Correct'));
  check('palette keeps first attempt as wrong', await page.locator('.pal >> nth=0').evaluate(b => b.classList.contains('wrong')));
  await page.click('[data-a=next]');
  await page.click('[data-a=reveal]');
  check('show answer', (await page.textContent('.feedback')).includes('correct answer is option'));
  await page.keyboard.press('ArrowRight');
  check('keyboard →', (await page.textContent('.qno')).startsWith('Question 3'));
  await page.keyboard.press('ArrowLeft');
  check('keyboard ←', (await page.textContent('.qno')).startsWith('Question 2'));
  await page.keyboard.press('ArrowRight');
  await page.keyboard.press(String(await currentAnswer()));
  check('keyboard 1–4 answers', (await page.locator('.opt.right').count()) === 1);
  await page.click('[data-a=mark]');
  check('bookmark counted', (await page.textContent('#nav')).includes('Bookmarked (1)'));
  check('mistakes counted', (await page.textContent('#nav')).includes('My mistakes (2)'));
  await go('#practice/mistakes');
  check('mistakes practice has 2', (await page.locator('.pal').count()) === 2);

  // Test mode: 10 questions from chapter 5, answer 7 right and 3 wrong.
  await go('#test');
  await page.click('[data-a=none]');
  await page.check('.ch-pick input[value="5"]');
  await page.selectOption('[data-i=n]', '10');
  await page.click('[data-a=start]');
  await page.waitForTimeout(300);
  check('test has 10 questions', (await page.locator('.pal').count()) === 10);
  check('timer running', /⏱ \d+:\d\d/.test(await page.textContent('.timer')));
  let feedbackShown = false;
  for (let k = 0; k < 10; k++) {
    const ans = await currentAnswer();
    await page.click('.opt[data-o="' + (k < 7 ? ans : (ans % 4) + 1) + '"]');
    if (await page.locator('.feedback').count()) feedbackShown = true;
    if (k < 9) await page.click('[data-a=next]');
  }
  check('no feedback during the test', !feedbackShown);
  await page.click('[data-a=submit]');
  await page.waitForTimeout(300);
  check('score 7/10', (await page.textContent('.ring')).includes('7/10'), await page.textContent('.ring'));
  check('review lists 10', (await page.locator('.rv').count()) === 10);
  await page.click('[data-f=wrong]');
  check('filter shows the 3 wrong', (await page.locator('.rv:visible').count()) === 3);
  await go('#history');
  check('history row saved', (await page.locator('.ch-table tr').count()) === 2);

  // Unanswered submit asks for confirmation.
  await go('#test/1/5/0');
  let asked = false;
  page.once('dialog', d => { asked = true; d.dismiss(); });
  await page.click('[data-a=submit]');
  check('confirm before submitting unanswered', asked && (await page.locator('.ring').count()) === 0);

  await page.screenshot({ path: path.join(SHOTS, 'test.png') });
  await go('#practice/9');
  await page.click('.opt[data-o="3"]');
  await page.screenshot({ path: path.join(SHOTS, 'desktop.png') });
  await go('#home');
  await page.screenshot({ path: path.join(SHOTS, 'home.png') });

  await page.setViewportSize({ width: 390, height: 844 });
  for (const h of ['#home', '#practice/1', '#practice/12', '#test', '#test/1-2/10/10']) {
    await go(h);
    const o = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    check('no horizontal overflow on phone ' + h, o <= 0, o);
  }
  await go('#practice/1');
  await page.screenshot({ path: path.join(SHOTS, 'mobile.png') });

  check('no console errors', errors.length === 0, errors.join(' | '));
  console.log(out.join('\n'));
  console.log('\n' + out.filter(x => x.startsWith('PASS')).length + ' passed, ' + out.filter(x => x.startsWith('FAIL')).length + ' failed');
  await browser.close();
})();
