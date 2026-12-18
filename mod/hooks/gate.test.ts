import { expect, test } from 'claude-code/testing'
import type { TestBody } from 'claude-code/testing'

import { addLine, asksQuestion, decide, endGoalQuestion, hash, isComplex } from './gate'
import { GOLDEN } from './golden-cases'
import { ENTER_BUDGET_MS, LOG_READ_MS } from './register'
import { POINTS, paths, score } from './rubric'

const TYPED = { origin: { kind: 'composer' }, wait: false } as const

// Stands for the engine's clock: each read is 3 ms after the last.
const clock = (on: Parameters<TestBody>[1]) => {
  let now = 1000
  on('clock.now', () => ({ value: (now += 3) }))
}

test('every labelled example gets its labelled verdict and points', async () => {
  for (const c of GOLDEN) {
    const isSkip = /!!\s*$/.test(c.prompt)
    const decision = decide(c.prompt.replace(/\s*!!\s*$/, ''), c.claudeLast ?? undefined)
    // A trailing "!!" is sent whatever the score, which the labels call "pass".
    expect(`${c.id}: ${isSkip ? 'pass' : decision.verdict}`).toBe(`${c.id}: ${c.verdict}`)

    if (c.met !== null) {
      const met = POINTS.filter(p => score(c.prompt).points[p].met)
      expect(`${c.id}: ${met.join(',')}`).toBe(`${c.id}: ${POINTS.filter(p => c.met?.includes(p)).join(',')}`)
    }
  }
})

test('pure rule: everyday messages', async () => {
  const done = 'Done. All 42 tests pass.'

  expect(decide("Let's make a web page.").verdict).toBe('hold')
  // Scoring v5: the bare request still meets Goal (held as before) but has no bar: 0/10.
  expect(decide("Let's make a web page.").score?.met).toBe(1)
  expect(decide("Let's make a web page.").score?.score10).toBe(0)
  expect(decide("Let's make a web page for the bakery").score?.score10).toBe(1.2)
  expect(decide('yes').verdict).toBe('bypass')
  expect(decide('fix it', 'I found a typo. Want me to fix it?').verdict).toBe('bypass')
  expect(decide('rename getUser to fetchUser in src/api/user.ts').verdict).toBe('pass')
  // A build request with only a goal and a place is still under 3 points.
  expect(decide('fix the crash in src/upload/handler.py').verdict).toBe('hold')
  expect(asksQuestion(done)).toBe(false)
  expect(hash(' Fix It ')).toBe(hash('fix it'))

  // A rejection with no direction is held; one that says what to change is not.
  expect(decide('no, not like that', done).role).toBe('vague_rejection')
  expect(decide('try again', done).verdict).toBe('hold')
  expect(decide('ok', done).verdict).toBe('bypass')
  expect(decide('no, keep the header blue and move the logo to the left side', done).verdict).toBe('bypass')
  expect(decide('no', 'Want me to push this?').verdict).toBe('bypass')

  // "make sure" is a check, not a build.
  expect(decide('make sure the tests pass').verdict).toBe('bypass')
  expect(decide('make sure you build me a dashboard').verdict).toBe('hold')
})

const SAMPLE_QUESTION =
  "Most of the tokens in my Claude usage are cached tokens, which is Claude reading the chat again. Only a small part is Claude writing. How do I make the cached share as small as possible and the writing share as large as possible. If that is impossible or there is an upper limit, tell me what it is and why"

test("explain requests and question-word prompts keep the placeholder rule", () => {
  // A short request to explain is not held (it is a small task, or a reply).
  expect(decide('Explain how the cache works and why it is cheaper than new tokens.').verdict).not.toBe('hold')
  // Anything left to build still counts.
  // Known gap: a prompt starting with a question word stays a question even when a
  // later sentence asks for a build (see tests/test_rubric_engine.py).
  expect(decide('How does the login work? Build me a new login page for the shop.').verdict).toBe('bypass')
  expect(decide('The login is slow. Build me a new login page for the shop.').verdict).toBe('hold')
  expect(decide('Explain the cache and make me a dashboard of my usage for the whole team this week').verdict).toBe('hold')
  expect(decide('Can you make me a dashboard of my usage for the whole team this week, and tell me why it is slow').verdict).toBe('hold')
})

// Same lists as tests/test_rubric_engine.py.
const STILL_QUESTIONS = [
  "Why does version 2.5 make the app crash?",
  "How does Next.js build pages?",
  "What does package.json add to the build?",
  "Why is login slow? I did not add anything new.",
  "How do I fix the login? I tried to rewrite it but it still fails.",
  "What is Make? Make is a build tool, right?",
  "Where is the Add button? Add is greyed out for me.",
  "Why does this throw?\nadd(1, 2)",
  "What does this SQL do?\nCREATE TABLE users (id int);",
  "What does this error mean?\nmake: *** [all] Error 1",
  "What does this Dockerfile line do?\nadd . /app",
  "Should we migrate to Postgres 16? Migrate scripts look scary.",
  "How does `npm run build` work? Build output goes to dist, right?",
  "Is a monorepo worth it for 3 apps?\nWe have web, mobile and api.\nBuild times are fine today.",
  "When should I use useEffect? Write-ups online disagree.",
  "Can I use Tailwind v4 with Vite 5.2? Create-vite templates seem outdated.",
  "Which is clearer?\nAdd item\nNew item",
  "What does this git log mean?\nAdd login page\nFix typo\nRefactor auth",
  "Are these the steps?\n1. Create a branch\n2. Push it\n3. Open a PR",
  "Is this the right order? First create the venv, then install deps?",
  "Is this correct? I run npm install. Then build the app with npm run build. Is that right?",
  "Is Postgres 16 out yet? Will we need to migrate our 15.4 cluster?",
  "What is Vue 3.4 like? Would you recommend it over React for a rewrite?",
  "Why is the CI red on main? Can we fix it by pinning pytest 8.1?",
  "What's the best ORM for Postgres? Could you also tell me how migrate differs from push?",
  "Is there a way to make sure the cache is warm before traffic arrives? Make sure as in guaranteed, not best effort, because our pods start cold every morning and the first users always see slow pages for several minutes.",
  "How does caching work? Build me a cache layer.",
]

const STILL_TASKS = [
  "Tell me what is going wrong with the payments. Then debug the webhook handler, update whatever is broken, run the whole test suite and deploy the result to production tonight please.",
  "Review the whole auth module, check every endpoint for missing permission checks, update the ones that are wrong and tell me which ones you changed and why.",
  "Explain how our caching layer in the backend works, including the eviction policy, the TTL settings, how invalidation happens across services, and why we chose Redis over Memcached back then",
  "Our checkout keeps timing out since the last deploy. What is causing it? Then fix it and add a regression test.",
  "The cart total is wrong for refunds. Have it create a credit note instead.",
  "Login is slow on mobile. Do a rewrite of the token refresh.",
  "Signup has no validation. Will need you to add email checks.",
  "The export job times out. Should be fixed by Friday, so make it run in a worker.",
  "The PDF export cuts off tables at page breaks. Could use a rewrite of the layout code, ideally with tests.",
  "The settings screen needs a dark mode toggle. Do not add new dependencies.",
  "The signup form has no validation and users submit empty emails all the time. Would be great to add email and password checks to it.",
  "Users get logged out after 5 minutes. Why is that happening and could you fix it?",
  "The modal won't close on Escape. Is there a quick fix? Implementing it would be great.",
  "The checkout page crashes on submit. What is wrong? Update the handler and remove the retry loop.",
  "The export is slow. Why? Rename the job, move it to a worker, and deploy it tonight.",
  "Search returns stale results since Monday. Is caching the cause? Please remove the cache and redeploy.",
  "The navbar overlaps the hero on mobile. Can it stick to the top instead? I need you to change the CSS so it does.",
  "Sales wants a CSV of last quarter's orders grouped by region. Can you generate it? Each region in its own sheet.",
  "The login is slow. Build me a new login page for the shop.",
  "Explain the cache and make me a dashboard of my usage for the whole team this week",
  "Can you make me a dashboard of my usage for the whole team this week, and tell me why it is slow",
  // An order next to the question, or a suggestion inside it.
  "My tokens are 97% cached. How do I make that smaller? Go ahead and do it.",
  "My tokens are 97% cached. How do I make that smaller? Then apply it.",
  "My tokens are 97% cached. How do I make that smaller? Then patch the code.",
  "My tokens are 97% cached. How do I make that smaller? Please hook it up for me.",
  "My tokens are 97% cached. How do I make that smaller? Please wire it up so the cache drops below 50% and the cost goes down for the team.",
  "Our tokens are 97% cached. What would it take to bring that down? Do whatever it takes and open a PR when it is done.",
  "Please. How do I set up the plugin on Windows? Walk me through it and do the steps for me where you can.",
  "Great. Why not just add tests for the parser now?",
  "Great. Why not just add tests for the parser now, covering every prompt in the benchmark file, and fix whatever fails?",
  "Thanks. Why don't you go ahead and add the export button to the history page, with CSV and JSON formats, and a date range picker as well?",
  "Next task. How about you add dark mode to the settings page with a toggle in the header, saving the choice per user and following the system setting?",
  "Ok. How about adding dark mode to the settings page, with a toggle in the header that saves the choice per user and follows the system theme by default?",
  "Great. What about writing the tests for the parser too, covering paths, questions and rejections, so the next refactor does not break anything?",
  "Configure eslint and prettier for the whole repo so every file follows the same style and the CI job fails on any lint error. How should the rules look?",
  "I need the login page wired up to the backend API so users can sign in with email and password and stay logged in. How do I start?",
  "Automate the weekly report so it runs every Monday morning, collects last week's scores and posts a summary in the team channel. When should it run?",
  "Send the weekly summary email to every founder with the top three missed points and the average score. Who is on the list?",
  "Run the migrations. Why are they failing?",
  "Debug the crash. Why does it happen?",
  "Test the parser. Why does it fail?",
  "Validate the input. What rules?",
  "Log every decision to a file. What format?",
  "Handle the empty-state when there are no prompts. What should it show?",
  "Automate the weekly report. When should it run?",
  "Send the weekly summary email to the team. Who is on the list?",
  // A question word that starts an instruction, or an order after a comma.
  "The PR is approved. When the checks pass, merge it and delete the branch.",
  "The sidebar works on desktop. When the screen is under 600px, collapse it into a hamburger menu and add a slide-in animation.",
  "The API is stable now. Where we call the old endpoint, switch to the v2 endpoint and add retry logic.",
  "The settings page is done. When a user saves, show a toast and log the event to analytics.",
  "The README has typos. Where it says colour, replace it with color.",
  "The tests are failing on CI. What is causing it, fix it and push.",
  "The API returns 500 on every POST. What is the cause and fix it.",
  "The parser is slow on big files. Which part is slowest, optimise it.",
  "The dashboard loads slowly. Which query is the bottleneck, rewrite it to use an index.",
  "It crashes on empty input. How do I guard against that, and add a test for it?",
  "The checkout page crashes on submit. Why does it crash, and please fix it.",
  "Our homepage feels slow. How to fix: lazy load the images, add a CDN and compress the bundle.",
  "This is slow. How to make it faster: cache the results in redis.",
  "The app crashes on launch. What I need is a fix and a test that covers it.",
  "The PR is approved. When the checks pass, merge it and delete the branch",
  "Our app is new. What is wrong and then deploy it.",
  "The page is slow. Why is that and how do we fix it, then deploy it.",
  "The settings page needs a dark mode toggle in the header that saves per user and follows the system theme by default. How do we start?",
]

// Known gap. A plain question after background sentences is
// scored, because the placeholder rule only bypasses a prompt that starts with a question
// word. Word-list rules for these let real tasks through unscored, so
// a closest-labelled-example match should decide them. When it does, this test
// fails: flip it to expect bypass (same list as KNOWN_GAPS in tests/test_rubric_engine.py).
const KNOWN_GAPS = [
  SAMPLE_QUESTION,
  "Thanks! How do I make the cache smaller?",
  "Our checkout keeps timing out since last week. What is causing it?",
  "My tokens are 97% cached. \u001cHow do I make that smaller?",
  "\ufeffMy tokens are 97% cached. How do I make that smaller?\ufeff",
  "My tokens are 97% cached. How do I make that smaller",
  "The cache is cold every morning. How do I warm it, tell me the options?",
  "It crashes on empty input. Why does that happen?!",
  "Our pods start cold. When does the cache warm up?",
  "The app was fine yesterday. What is wrong with it now.",
]

test('known gap: a question after background is not yet bypassed', () => {
  for (const asked of KNOWN_GAPS) {
    expect([asked, decide(asked).role === 'quick_ask']).toEqual([asked, false])
  }
})

test('a question that only mentions building is not held', () => {
  for (const asked of STILL_QUESTIONS) {
    expect([asked, decide(asked).verdict, decide(asked).role]).toEqual([asked, 'bypass', 'quick_ask'])
  }
})

test('a task with a question in it is still scored', () => {
  for (const task of STILL_TASKS) {
    expect([task, decide(task).role]).toEqual([task, 'task'])
  }
})

test('an instruction before a question is scored but not held', () => {
  // "Make sure ..." asks for something, so it is not a quick question; it is short, so never held.
  expect(decide("Make sure it is cached. Make sure it's fast. How do I check that?").verdict).toBe('pass')
})

test('pure rule: a complex task is 25+ words, a build verb, or 2+ files', async () => {
  const long = Array.from({ length: 25 }, () => 'word').join(' ')

  expect(isComplex(long)).toBe(true)
  expect(isComplex(long.split(' ').slice(1).join(' '))).toBe(false)
  expect(isComplex('build a dashboard')).toBe(true)
  expect(isComplex('compare src/a.ts with src/b.ts')).toBe(true)
  expect(isComplex('look at src/a.ts')).toBe(false)
})

test('the path rule stays fast on long runs of path characters (the Enter check has 300 ms)', async () => {
  const texts = ['a/', 'a-', 'a.', 'a_', 'a/b.', 'x ', '1.1.1.1:1/', 'localhost:', 'a.b:1/', '1.', '://a']
  for (const unit of texts) {
    const text = unit.repeat(Math.ceil(6000 / unit.length))
    const start = performance.now()
    paths(text)
    expect(`${unit}: ${performance.now() - start < 300}`).toBe(`${unit}: true`)
  }
  expect(paths('open http://localhost:5173/settings')).toEqual(['localhost:5173/settings'])
})

test("scoring stays fast on a long pasted log (within its share of the Enter check's 250 ms)", async () => {
  const texts = [
    'first '.repeat(5000),
    'first read it, then add it. ' + 'first '.repeat(5000),
    'a. '.repeat(8000),
    'the '.repeat(6000) + 'page',
    'add ' + 'should '.repeat(4000),
    '/'.repeat(9000),
    'x'.repeat(30000),
    'add it. '.repeat(2500) + 'make it better',
  ]
  // Scoring's share of the Enter check: its whole budget less the longest the hold log may take
  // to read (150 ms). Each text takes about 10 ms on a laptop and grows in step with its length,
  // so this passes on a slow CI machine and still fails a rule that blows up. The best of three
  // runs, because the first run of new code is slower while the engine warms up.
  const share = ENTER_BUDGET_MS - LOG_READ_MS
  for (const text of texts) {
    let best = Infinity
    for (let run = 0; run < 3; run++) {
      const start = performance.now()
      decide(text)
      best = Math.min(best, performance.now() - start)
    }
    expect(`${text.slice(0, 12)}: ${best < share ? 'in time' : `${best.toFixed(0)} ms`}`).toBe(`${text.slice(0, 12)}: in time`)
  }
})

test('the hold says what to add, from the missing points', async () => {
  const result = decide("Let's make a web page.").score

  expect(result?.met).toBe(1)
  // A bare request asks for its goal first, then the place.
  expect(result === undefined ? '' : addLine(result)).toMatch(/^goal .* and where /)
  expect(result === undefined ? '' : endGoalQuestion(result)).toMatch(/\?$/)
})

test('a vague rejection is held once per session, with its own note', async ($, on) => {
  clock(on)
  const entered: string[] = []
  on('session.messages', () => ({
    value: [{ role: 'assistant', text: 'Done. All 42 tests pass.', toolUses: [] }],
  }))
  on('prompt.submit', (_, e) => {
    entered.push(e.text)

    return { text: e.text }
  })

  const first = await $.prompt.submit({ text: 'no, not like that', ...TYPED })
  expect(first.drop).toMatch(/what should change\?/)
  expect(entered).toEqual([])

  // A different rejection later in the same session is not held again.
  const later = await $.prompt.submit({ text: 'try again', ...TYPED })
  expect(later.drop).toBeUndefined()
  expect(entered).toEqual(['try again'])
})

test('a weak build prompt is held once, then sent on the second Enter', async ($, on) => {
  clock(on)
  const entered: string[] = []
  const filled: string[] = []
  on('session.messages', () => ({ value: [] }))
  on('prompt.fill', (_, e) => {
    filled.push(e.text)

    return { isFilled: true, text: e.text, cursor: e.text.length }
  })
  on('prompt.submit', (_, e) => {
    entered.push(e.text)

    return { text: e.text }
  })

  const first = await $.prompt.submit({ text: "Let's make a web page.", ...TYPED })
  expect(first.drop).toMatch(/Headroom held this prompt/)
  expect(first.drop).toMatch(/checked in 3 ms/)
  expect(entered).toEqual([])
  // The mod must not fill the box: Claude Code restores a dropped prompt itself.
  expect(filled).toEqual([])

  const second = await $.prompt.submit({ text: "Let's make a web page.", ...TYPED })
  expect(second.drop).toBeUndefined()
  expect(entered).toEqual(["Let's make a web page."])
})

test('approvals and answers to Claude go straight through', async ($, on) => {
  clock(on)
  const entered: string[] = []
  on('session.messages', () => ({
    value: [{ role: 'assistant', text: 'I found a typo. Want me to fix it?', toolUses: [] }],
  }))
  on('prompt.submit', (_, e) => {
    entered.push(e.text)

    return { text: e.text }
  })

  for (const text of ['yes', 'approve', 'fix it']) {
    expect((await $.prompt.submit({ text, ...TYPED })).drop).toBeUndefined()
  }

  expect(entered).toEqual(['yes', 'approve', 'fix it'])
})

test('a trailing !! skips the hold and is removed from the prompt', async ($, on) => {
  on('prompt.submit', (_, e) => ({ text: e.text }))

  const sent = await $.prompt.submit({ text: 'make a web page !!', ...TYPED })
  expect(sent.text).toBe('make a web page')

  const noSpace = await $.prompt.submit({ text: 'build me a dashboard!!', ...TYPED })
  expect(noSpace.text).toBe('build me a dashboard')
})

test('a small clear request passes, and a 3-4 point prompt is sent with a one-line tip', async ($, on) => {
  clock(on)
  const tips: string[] = []
  on('session.messages', () => ({ value: [] }))
  on('ui.toast', (_, e) => {
    tips.push(e.text)

    return { value: undefined }
  })
  on('prompt.submit', (_, e) => ({ text: e.text }))

  const small = await $.prompt.submit({ text: 'rename getUser to fetchUser in src/api/user.ts', ...TYPED })
  expect(small.drop).toBeUndefined()
  expect(tips).toEqual([])

  const middling = await $.prompt.submit({
    text: "The checkout button stopped working after yesterday's deploy. Fix it, the code is in src/checkout/.",
    ...TYPED,
  })
  expect(middling.drop).toBeUndefined()
  expect(tips.length).toBe(1)
  expect(tips[0]).toMatch(/^3\.8\/10\. Tip: add /)
})

test('prompts the user did not type are never held', async ($, on) => {
  on('prompt.submit', (_, e) => ({ text: e.text }))

  const sent = await $.prompt.submit({
    text: 'make a web page',
    origin: { kind: 'task-notification' },
    wait: false,
  })
  expect(sent.drop).toBeUndefined()
})

test('fails open: an error while checking lets the prompt through', async ($, on) => {
  clock(on)
  on('session.messages', () => {
    throw new Error('transcript unavailable')
  })
  on('prompt.submit', (_, e) => ({ text: e.text }))

  const sent = await $.prompt.submit({ text: 'make a web page', ...TYPED })
  expect(sent.drop).toBeUndefined()
  expect(sent.text).toBe('make a web page')
})

test('a weak prompt is held once in all chats; a vague rejection once in each chat', async ($, on) => {
  clock(on)
  const chat = { id: 'chat-a' }
  const entered: string[] = []
  on('session.id', () => ({ value: chat.id }))
  on('session.messages', () => ({
    value: [{ role: 'assistant', text: 'Done. All 42 tests pass.', toolUses: [] }],
  }))
  on('prompt.submit', (_, e) => {
    entered.push(e.text)

    return { text: e.text }
  })

  expect((await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })).drop).toMatch(/held this prompt/)
  expect(entered).toEqual([])

  // One hold per unique prompt: typed again in another chat, it is sent unchanged.
  chat.id = 'chat-b'
  expect((await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })).drop).toBeUndefined()
  expect(entered).toEqual(['build me a dashboard'])

  // And in the first chat too.
  chat.id = 'chat-a'
  expect((await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })).drop).toBeUndefined()
  expect(entered).toEqual(['build me a dashboard', 'build me a dashboard'])

  // A vague rejection is held once per chat: the same words are held
  // once in each chat, and any rejection after that one goes through.
  expect((await $.prompt.submit({ text: 'no, not like that', ...TYPED })).drop).toMatch(/what should change\?/)
  expect((await $.prompt.submit({ text: 'try again', ...TYPED })).drop).toBeUndefined()
  chat.id = 'chat-b'
  expect((await $.prompt.submit({ text: 'no, not like that', ...TYPED })).drop).toMatch(/what should change\?/)
  expect((await $.prompt.submit({ text: 'no, not like that', ...TYPED })).drop).toBeUndefined()
  expect((await $.prompt.submit({ text: 'try again', ...TYPED })).drop).toBeUndefined()
})

test('without a chat id every chat shares one memory (fail open)', async ($, on) => {
  clock(on)
  on('session.id', () => {
    throw new Error('no id')
  })
  on('session.messages', () => ({ value: [] }))
  on('prompt.submit', (_, e) => ({ text: e.text }))

  expect((await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })).drop).toMatch(/held this prompt/)
  expect((await $.prompt.submit({ text: 'build me a dashboard', ...TYPED })).drop).toBeUndefined()
})
