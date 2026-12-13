/**
 * Turns a spoken sentence into a task draft, entirely on this device — nothing is sent to any AI service.
 * Understands English, Hindi (Devanagari, as Chrome's hi-IN gives it) and Hinglish (romanised Hindi).
 *
 *   "Kal tak Rahul ko Dr Mehta ki file cover design bhejni hai, urgent hai.
 *    Pehle client se colour confirm karna, phir final design bhejna."
 *   → title "Dr Mehta ki file cover design bhejni", for Rahul, due tomorrow, high priority,
 *     milestones ["Client se colour confirm karna", "Final design bhejna"]
 *
 * The result is only a draft: the person always reviews it in the task form before anything is saved.
 */

export type Priority = "low" | "medium" | "high" | "critical";

export interface VoicePerson {
  id: number;
  full_name: string;
}

export interface VoiceDraft {
  title: string;
  description: string;
  priority: Priority;
  due_date: string | null; // YYYY-MM-DD
  assignee_ids: number[];
  /** A name matched several people ("Aditi"): the person picks in the form. */
  ambiguous: { said: string; options: VoicePerson[] }[];
  /** Looked like a name ("Mohan ko") but matched nobody this user may assign to. */
  unmatched: string[];
  milestones: string[];
  /** Short notes on what was understood, shown above the form. */
  understood: string[];
}

// ----------------------------------------------------------------------------- text helpers

const L = "\\p{L}\\p{M}"; // letters + combining marks (Devanagari vowel signs)
/** Whole-word regex that also works for Devanagari (\b doesn't). */
function word(src: string, flags = "giu"): RegExp {
  return new RegExp(`(?<![${L}\\d])(?:${src})(?![${L}])`, flags);
}
const has = (text: string, src: string) => word(src, "iu").test(text);

function cleanSpaces(s: string): string {
  return s.replace(/\s+/g, " ").replace(/\s+([,.!?।])/g, "$1").trim();
}

function capitalise(s: string): string {
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : s;
}

function iso(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function addDays(d: Date, n: number): Date {
  const x = new Date(d.getFullYear(), d.getMonth(), d.getDate());
  x.setDate(x.getDate() + n);
  return x;
}

const DAY_FMT = (d: Date) =>
  d.toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" });

// ----------------------------------------------------------------------------- names (incl. Devanagari)

const DEV_VOWELS: Record<string, string> = {
  "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au",
  "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o", "ॅ": "e",
};
const DEV_CONS: Record<string, string> = {
  "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
  "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
  "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh",
  "ष": "sh", "स": "s", "ह": "h", "ळ": "l", "क़": "k", "ख़": "kh", "ग़": "g", "ज़": "z", "ड़": "d", "ढ़": "dh", "फ़": "f",
};

/** Rough Devanagari → Latin, good enough to compare names ("राहुल" → "rahul"). */
export function transliterate(s: string): string {
  const t = s.normalize("NFC");
  let out = "";
  for (let i = 0; i < t.length; i++) {
    const c = t[i];
    if (DEV_CONS[c] !== undefined) {
      out += DEV_CONS[c];
      const next = t[i + 1];
      // inherent "a" unless a vowel sign or virama follows
      if (next !== "्" && !(next && DEV_VOWELS[next] !== undefined && /[ा-ौॉॅ]/.test(next))) out += "a";
    } else if (DEV_VOWELS[c] !== undefined) {
      out += DEV_VOWELS[c];
    } else if (c === "्" || c === "ं" || c === "ँ" || c === "ः" || c === "़") {
      if (c === "ं" || c === "ँ") out += "n";
    } else {
      out += c;
    }
  }
  return out.toLowerCase();
}

/** Consonant skeleton: "Sathish" / "Satish" / "सतीश" → "sts". */
export function skeleton(s: string): string {
  let t = /[ऀ-ॿ]/.test(s) ? transliterate(s) : s.toLowerCase();
  t = t
    .replace(/[^a-z]/g, "")
    .replace(/chh/g, "c").replace(/ch/g, "c").replace(/sh/g, "s").replace(/th/g, "t").replace(/dh/g, "d")
    .replace(/bh/g, "b").replace(/kh/g, "k").replace(/gh/g, "g").replace(/ph/g, "f").replace(/jh/g, "j")
    .replace(/w/g, "v").replace(/z/g, "j").replace(/q/g, "k").replace(/ck/g, "k").replace(/x/g, "ks")
    .replace(/[aeiou]/g, "")
    .replace(/(.)\1+/g, "$1");
  return t;
}

const HONORIFICS = /^(ji|sir|madam|mam|maam|bhai|bhaiya|didi|जी|सर|मैडम|भाई|भैया|दीदी)$/i;
const NOT_NAMES = new Set([
  "usko", "isko", "unko", "inko", "sabko", "mujhe", "hamko", "humko", "kisko", "client", "customer", "doctor", "dr",
  "उसको", "इसको", "उनको", "सबको", "मुझे", "हमको", "क्लाइंट", "team", "sab", "sabhi", "aap", "tum", "file", "design",
  "kal", "aaj", "parso", "office", "boss", "company", "party", "vendor", "printer", "भेजो", "को", "ko",
]);
const SELF = "me|myself|mujhe|mujhko|mera|meri|mere|khud|apne|apna|apni|self|मुझे|मुझको|मेरा|मेरी|मेरे|खुद|ख़ुद|अपना|अपनी|अपने";

function nameParts(full: string): string[] {
  return full
    .replace(/\(.*?\)/g, " ")
    .split(/\s+/)
    .map((p) => p.replace(/[^\p{L}\p{M}]/gu, ""))
    .filter((p) => p.length >= 2 && !/^(mr|mrs|ms|dr|sh|shri|smt)$/i.test(p));
}

function wordMatchesName(w: string, part: string): boolean {
  const dev = /[ऀ-ॿ]/.test(w);
  if (!dev && w.toLowerCase() === part.toLowerCase()) return true;
  const a = skeleton(w);
  const b = skeleton(part);
  if (!a || !b || a !== b) return false;
  // Devanagari: the skeleton is all we have. Latin: avoid tiny skeletons matching random words.
  return dev ? b.length >= 2 : b.length >= 3 && Math.abs(w.length - part.length) <= 2;
}

interface NameHit {
  start: number;
  end: number;
  said: string;
  people: VoicePerson[];
}

function findPeople(text: string, people: VoicePerson[]): NameHit[] {
  const tokens = [...text.matchAll(/[\p{L}\p{M}]+/gu)].map((m) => ({ w: m[0], i: m.index ?? 0 }));
  const hits: NameHit[] = [];
  for (let k = 0; k < tokens.length; k++) {
    const t = tokens[k];
    if (NOT_NAMES.has(t.w.toLowerCase()) || t.w.length < 2) continue;
    // Best match wins: exact first name > sounds-like first name > exact surname > sounds-like surname.
    const score = (p: VoicePerson) => {
      const parts = nameParts(p.full_name);
      let best = 0;
      parts.forEach((part, i) => {
        if (!wordMatchesName(t.w, part)) return;
        const exact = t.w.toLowerCase() === part.toLowerCase();
        best = Math.max(best, (i === 0 ? 2 : 0) + (exact ? 1 : 0) + 1);
      });
      return best;
    };
    const scored = people.map((p) => ({ p, s: score(p) })).filter((x) => x.s > 0);
    if (!scored.length) continue;
    const top = Math.max(...scored.map((x) => x.s));
    const cands = scored.filter((x) => x.s === top).map((x) => x.p);
    // "Aditi Sharma": the next word narrows it down.
    let end = t.i + t.w.length;
    let said = t.w;
    let chosen = cands;
    const nxt = tokens[k + 1];
    if (nxt && cands.length > 1) {
      const narrowed = cands.filter((p) => nameParts(p.full_name).slice(1).some((part) => wordMatchesName(nxt.w, part)));
      if (narrowed.length) {
        chosen = narrowed;
        end = nxt.i + nxt.w.length;
        said = `${t.w} ${nxt.w}`;
        k++;
      }
    } else if (nxt && cands.length === 1 && nameParts(cands[0].full_name).slice(1).some((part) => wordMatchesName(nxt.w, part))) {
      end = nxt.i + nxt.w.length;
      said = `${t.w} ${nxt.w}`;
      k++;
    }
    // swallow "ji / sir / bhai"
    const after = tokens[k + 1];
    if (after && HONORIFICS.test(after.w)) {
      end = after.i + after.w.length;
      k++;
    }
    const prev = hits[hits.length - 1];
    if (prev && prev.people.length === 1 && chosen.length === 1 && prev.people[0].id === chosen[0].id && t.i - prev.end <= 2) {
      prev.end = end;
      continue;
    }
    hits.push({ start: t.i, end, said, people: chosen });
  }
  return hits;
}

// ----------------------------------------------------------------------------- dates

const NUM_WORDS: Record<string, number> = {
  one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, fifteen: 15,
  ek: 1, do: 2, teen: 3, tin: 3, char: 4, chaar: 4, paanch: 5, panch: 5, chhe: 6, che: 6, chah: 6, saat: 7, sat: 7,
  aath: 8, ath: 8, nau: 9, das: 10, pandrah: 15,
  "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "छः": 6, "सात": 7, "आठ": 8, "नौ": 9, "दस": 10, "पंद्रह": 15,
};
const NUM = `\\d{1,2}|${Object.keys(NUM_WORDS).join("|")}`;
const toNum = (s: string) => (/^\d+$/.test(s) ? Number(s) : NUM_WORDS[s.toLowerCase()] ?? NaN);

const WEEKDAYS: [number, string][] = [
  [1, "monday|somvar|somwar|सोमवार"],
  [2, "tuesday|mangalvar|mangalwar|मंगलवार"],
  [3, "wednesday|budhvar|budhwar|बुधवार"],
  [4, "thursday|guruvar|guruwar|brihaspativar|veervar|virvar|गुरुवार|बृहस्पतिवार|वीरवार"],
  [5, "friday|shukravar|shukrawar|sukravar|शुक्रवार"],
  [6, "saturday|shanivar|shaniwar|sanivar|शनिवार"],
  [0, "sunday|ravivar|raviwar|itvar|itwar|etwar|रविवार|इतवार"],
];
const MONTHS: [number, string][] = [
  [0, "january|jan|janvari|जनवरी"], [1, "february|feb|farvari|फरवरी|फ़रवरी"], [2, "march|mar|मार्च"],
  [3, "april|apr|अप्रैल"], [4, "may|मई"], [5, "june|jun|जून"], [6, "july|jul|जुलाई"], [7, "august|aug|अगस्त"],
  [8, "september|sept|sep|सितंबर|सितम्बर"], [9, "october|oct|अक्टूबर"], [10, "november|nov|नवंबर|नवम्बर"],
  [11, "december|dec|दिसंबर|दिसम्बर"],
];
const NEXT = "next|agle|agla|agli|अगले|अगला|अगली";
const BY = "(?:\\s*(?:tak|tk|by|before|till|until|se pehle|se pahle|तक|से पहले))?";

export interface DateHit {
  date: Date;
  label: string;
  start: number;
  end: number;
}

function findDates(text: string, today: Date): DateHit[] {
  const found: DateHit[] = [];
  const add = (re: RegExp, fn: (m: RegExpExecArray) => { date: Date; label: string } | null) => {
    re.lastIndex = 0;
    let m: RegExpExecArray | null;
    while ((m = re.exec(text))) {
      const r = fn(m);
      if (r) found.push({ ...r, start: m.index, end: m.index + m[0].length });
    }
  };
  // "15 tareekh", "15th", "15 November", "November 15", "15/11"
  add(word(`(\\d{1,2})(?:st|nd|rd|th)?\\s*(?:${MONTHS.map((x) => x[1]).join("|")})${BY}`), (m) => {
    const mon = MONTHS.find(([, re]) => word(re, "iu").test(m[0]))![0];
    let d = new Date(today.getFullYear(), mon, Number(m[1]));
    if (d < addDays(today, -1)) d = new Date(today.getFullYear() + 1, mon, Number(m[1]));
    return { date: d, label: m[0].trim() };
  });
  add(word(`(?:${MONTHS.map((x) => x[1]).join("|")})\\s*(\\d{1,2})(?:st|nd|rd|th)?${BY}`), (m) => {
    const mon = MONTHS.find(([, re]) => word(re, "iu").test(m[0]))![0];
    let d = new Date(today.getFullYear(), mon, Number(m[1]));
    if (d < addDays(today, -1)) d = new Date(today.getFullYear() + 1, mon, Number(m[1]));
    return { date: d, label: m[0].trim() };
  });
  add(word(`(\\d{1,2})(?:st|nd|rd|th)?\\s*(?:tareekh|tarikh|tarik|tarakh|date|तारीख|तारीख़|तारिख)${BY}`), (m) => {
    const day = Number(m[1]);
    let d = new Date(today.getFullYear(), today.getMonth(), day);
    if (d < today) d = new Date(today.getFullYear(), today.getMonth() + 1, day);
    return { date: d, label: m[0].trim() };
  });
  add(new RegExp(`(?<!\\d)(\\d{1,2})[/-](\\d{1,2})(?:[/-](\\d{2,4}))?(?!\\d)${BY}`, "giu"), (m) => {
    const day = Number(m[1]);
    const mon = Number(m[2]) - 1;
    if (mon < 0 || mon > 11 || day < 1 || day > 31) return null;
    let y = m[3] ? Number(m[3].length === 2 ? `20${m[3]}` : m[3]) : today.getFullYear();
    if (!m[3] && new Date(y, mon, day) < today) y += 1;
    return { date: new Date(y, mon, day), label: m[0] };
  });
  // "3 din mein", "in 3 days", "teen din baad"
  add(word(`(?:in|within)\\s+(${NUM})\\s+days?`), (m) => ({ date: addDays(today, toNum(m[1])), label: m[0] }));
  add(word(`(${NUM})\\s*(?:din|dino|dinon|days?|दिन|दिनों)\\s*(?:mein|me|mai|main|में|baad|bad|later|ke andar|के अंदर|के बाद|बाद)${BY}`), (m) => ({
    date: addDays(today, toNum(m[1])),
    label: m[0],
  }));
  // weekdays, optionally "next" / "agle"
  for (const [dow, names] of WEEKDAYS) {
    add(word(`(?:(${NEXT})\\s+)?(?:${names})${BY}`), (m) => {
      let diff = (dow - today.getDay() + 7) % 7 || 7;
      if (m[1]) {
        // "next Monday": the one in next calendar week (weeks start Monday)
        const toNextMonday = ((1 - today.getDay() + 7) % 7) || 7;
        diff = toNextMonday + ((dow + 6) % 7);
      }
      return { date: addDays(today, diff), label: m[0].trim() };
    });
  }
  // week / month
  add(word(`(?:${NEXT})\\s+(?:week|hafte|hafta|haftey|sapta|हफ्ते|हफ़्ते|सप्ताह)(?:\\s+(?:tak|तक))?`), () => {
    const toNextMonday = ((1 - today.getDay() + 7) % 7) || 7;
    return { date: addDays(today, toNextMonday + 5), label: "next week" };
  });
  add(word(`(?:this week|is hafte|isi hafte|week end|weekend|इस हफ्ते|इसी हफ्ते)(?:\\s+(?:tak|तक))?`), () => {
    const toSat = (6 - today.getDay() + 7) % 7;
    return { date: addDays(today, toSat), label: "this week" };
  });
  add(word(`(?:month end|end of (?:the )?month|mahine ke (?:end|ant|aakhir|akhir)|महीने के (?:अंत|आखिर|आख़िर))(?:\\s+(?:tak|तक))?`), () => ({
    date: new Date(today.getFullYear(), today.getMonth() + 1, 0),
    label: "month end",
  }));
  // relative days
  add(word(`(?:day after tomorrow|parso|parson|parsoon|परसों|परसो)${BY}`), (m) => ({ date: addDays(today, 2), label: m[0].trim() }));
  add(word(`(?:tomorrow|kal|kaal|कल)${BY}`), (m) => ({ date: addDays(today, 1), label: m[0].trim() }));
  add(word(`(?:today|aaj|aj|आज|eod|end of (?:the )?day)${BY}`), (m) => ({ date: today, label: m[0].trim() }));

  // A word like "by / on / before" said just before the date belongs to it.
  for (const f of found) {
    const pre = /(?:^|\s)(?:by|on|before|till|until|latest by|no later than)\s+$/i.exec(text.slice(0, f.start));
    if (pre) f.start -= pre[0].length;
  }
  // The most specific mention wins (an exact date beats "kal"); ties go to the first one said.
  found.sort((a, b) => b.end - b.start - (a.end - a.start) || a.start - b.start);
  return found;
}

function findTimes(text: string): { said: string; start: number; end: number }[] {
  const res = [
    word(`(?:at\\s+)?(\\d{1,2})(?:[:.](\\d{2}))?\\s*(?:baje|बजे|pm|am|p\\.m\\.|a\\.m\\.|o'?clock)${BY}`),
    word(`(?:in the\\s+)?(?:subah|morning|dopahar|dopehar|afternoon|shaam|sham|evening|raat|night|सुबह|दोपहर|शाम|रात)${BY}`),
  ];
  const out: { said: string; start: number; end: number }[] = [];
  for (const re of res) for (const m of text.matchAll(re)) out.push({ said: m[0].trim(), start: m.index ?? 0, end: (m.index ?? 0) + m[0].length });
  return out.sort((a, b) => a.start - b.start);
}

// ----------------------------------------------------------------------------- priority

const PRIORITY: [Priority, string][] = [
  ["low", "low priority|no hurry|koi jaldi nahi|koi jaldi nahin|jaldi nahi hai|aaram se|aram se|jab time mile|whenever free|when free|कोई जल्दी नहीं|आराम से|जब टाइम मिले"],
  ["critical", "very urgent|bahut urgent|bohot urgent|bahut zaroori|bahut jaruri|bahut jaroori|emergency|critical|turant|abhi ke abhi|immediately|asap|top priority|बहुत ज़रूरी|बहुत जरूरी|बहुत अर्जेंट|तुरंत|अभी के अभी|इमरजेंसी"],
  ["high", "urgent|jaldi|jldi|important|zaroori|zaruri|jaruri|jaroori|high priority|priority|ज़रूरी|जरूरी|जल्दी|अर्जेंट|इंपॉर्टेंट"],
];

function findPriority(text: string): { p: Priority; said: string } | null {
  for (const [p, words] of PRIORITY) {
    const m = word(words, "iu").exec(text);
    if (m) return { p, said: m[0] };
  }
  return null;
}

// ----------------------------------------------------------------------------- milestones

const FIRST = "first|firstly|pehle|pahle|sabse pehle|पहले|सबसे पहले|step one|step 1";
const THEN = "then|after that|and then|next|phir|fir|uske baad|uske bad|iske baad|iske bad|uske baad mein|finally|lastly|last mein|aakhir mein|akhir mein|end mein|फिर|उसके बाद|इसके बाद|आखिर में|आख़िर में|अंत में|step two|step 2|step three|step 3";

function splitSteps(text: string): { head: string; steps: string[] } | null {
  const markers = [...text.matchAll(word(`${FIRST}|${THEN}`))];
  const firsts = markers.filter((m) => word(FIRST, "iu").test(m[0]));
  if (markers.length < 2 || (!firsts.length && markers.length < 2)) return null;
  const head = text.slice(0, markers[0].index).trim();
  const steps: string[] = [];
  markers.forEach((m, i) => {
    const from = (m.index ?? 0) + m[0].length;
    const to = i + 1 < markers.length ? markers[i + 1].index : text.length;
    const s = text.slice(from, to).replace(/^[\s,.;:-]+|[\s,.;:-]+$/g, "").replace(/^(?:and|aur|और)\s+/i, "");
    if (s.split(/\s+/).length >= 2) steps.push(s);
  });
  return steps.length >= 2 ? { head, steps } : null;
}

// ----------------------------------------------------------------------------- title

const FILLER = [
  "remind(?:\\s+me)?(?:\\s+to)?|yaad dilana|याद दिलाना",
  "please|plz|pls|kripya|कृपया",
  "(?:ek|one|a|एक)\\s+(?:task|kaam|काम|टास्क)",
  "(?:new\\s+)?task|टास्क",
  "(?:create|add|make|banao|bana do|banado|add karo|add kar do|daal do|dal do|likh lo|note karo|बनाओ|बना दो|ऐड करो|डाल दो)",
  "(?:assign|give|de do|dedo|दे दो)(?:\\s+(?:to|it to|karo|kar do))?",
  "(?:ke liye|ke lie|for|के लिए)",
  "(?:karna|karni|karne|krna)\\s+(?:hai|hain|he|h|है|हैं)",
  "hai|hain|he|है|हैं",
  "(?:ko|को)",
];

function makeTitle(raw: string): string {
  let t = ` ${raw} `;
  for (const f of FILLER) t = t.replace(word(f), " ");
  t = cleanSpaces(t)
    .replace(/^[\s,.;:–-]+|[\s,.;:–-]+$/g, "")
    .replace(/^(?:and|aur|और|ki|का|की|ke|to)\s+/i, "")
    .replace(/\s+(?:and|aur|और)$/i, "");
  t = capitalise(t);
  if (t.length > 120) t = `${t.slice(0, 117).replace(/\s+\S*$/, "")}…`;
  return t;
}

function removeRanges(text: string, ranges: { start: number; end: number }[]): string {
  let out = "";
  let pos = 0;
  for (const r of [...ranges].sort((a, b) => a.start - b.start)) {
    if (r.start < pos) continue;
    out += `${text.slice(pos, r.start)} `;
    pos = r.end;
  }
  return out + text.slice(pos);
}

// ----------------------------------------------------------------------------- main

/**
 * @param people  who this user may put on a task (the Boss: all employees; others: themselves + allowed people)
 * @param me      the person speaking (used for "mujhe / myself" and as the default for employees)
 * @param today   local date (the phone is in India time)
 */
export function parseVoiceTask(
  spoken: string,
  opts: { people: VoicePerson[]; me: VoicePerson | null; isBoss: boolean; today?: Date },
): VoiceDraft {
  const text = cleanSpaces(spoken.normalize("NFC"));
  const today = opts.today ?? new Date();
  const understood: string[] = [];
  const remove: { start: number; end: number }[] = [];

  // People. Words around the name ("Rahul ko", "for Rahul") are filler for the title.
  const others = opts.people.filter((p) => p.id !== opts.me?.id);
  const hits = findPeople(text, others);
  const ids = new Set<number>();
  const ambiguous: VoiceDraft["ambiguous"] = [];
  for (const h of hits) {
    if (h.people.length === 1) ids.add(h.people[0].id);
    else if (!ambiguous.some((a) => a.said.toLowerCase() === h.said.toLowerCase())) ambiguous.push({ said: h.said, options: h.people });
    const before = text.slice(0, h.start);
    const pre = /(?:\b(?:for|to|assign to|give to|tell|ask)\s+)$/i.exec(before);
    const post = new RegExp(`^\\s*(?:ko|को|ke liye|के लिए|se|से|ka|ki|ke|का|की|के)?(?![${L}])`, "iu").exec(text.slice(h.end));
    remove.push({ start: pre ? h.start - pre[0].length : h.start, end: h.end + (post ? post[0].length : 0) });
  }
  const selfRe = word(`${SELF}`);
  let saidSelf = false;
  for (const m of text.matchAll(selfRe)) {
    saidSelf = true;
    remove.push({ start: m.index ?? 0, end: (m.index ?? 0) + m[0].length });
  }

  // Names said with "ko / को" that matched nobody this user may assign to.
  const unmatched: string[] = [];
  for (const m of text.matchAll(new RegExp(`([\\p{Lu}][${L}]+)\\s+(?:ko)(?![${L}])`, "gu"))) {
    const name = m[1];
    const inHit = hits.some((h) => (m.index ?? 0) >= h.start && (m.index ?? 0) < h.end);
    if (!inHit && !NOT_NAMES.has(name.toLowerCase()) && !word(SELF, "iu").test(name) && name.length >= 3 && !/^(Dr|Mr|Client)$/i.test(name)) {
      unmatched.push(name);
    }
  }

  // Nobody named → it's the speaker's own task (the Boss too: his own to-do list).
  if (opts.me && (saidSelf || (!ids.size && !ambiguous.length && !unmatched.length))) ids.add(opts.me.id);

  // Due date and time
  const dates = findDates(text, today);
  const d = dates[0] ?? null;
  let due: string | null = null;
  if (d) {
    due = iso(d.date);
    understood.push(`Due ${DAY_FMT(d.date)} (“${d.label}”)`);
  }
  remove.push(...dates);
  const times = findTimes(text);
  remove.push(...times);
  const time = times.length ? times.map((t) => t.said.replace(word(`tak|tk|by|तक`), "").trim()).join(" ") : null;

  // Priority
  const pr = findPriority(text);
  if (pr) {
    const m = word(pr.said.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "iu").exec(text);
    if (m) remove.push({ start: m.index, end: m.index + m[0].length });
    understood.push(`Priority ${pr.p} (“${pr.said}”)`);
  }

  // Milestones: "pehle …, phir …, uske baad …"
  const stripped = removeRanges(text, remove);
  const split = splitSteps(stripped);
  let title: string;
  let milestones: string[] = [];
  if (split) {
    milestones = split.steps.map(makeTitle).filter((s) => s.length >= 3).slice(0, 12);
    title = makeTitle(split.head);
    if (title.length < 6) title = milestones[milestones.length - 1] ?? title;
    if (milestones.length) understood.push(`${milestones.length} steps → milestones`);
  } else {
    // The first sentence is the task; anything after it stays in the description.
    const first = stripped.split(/[.!?।]\s+/)[0] ?? stripped;
    title = makeTitle(first);
  }
  if (title.length < 3) title = "Task from voice note";

  const people = [...ids].map((id) => opts.people.find((p) => p.id === id)?.full_name).filter(Boolean);
  if (people.length) understood.unshift(`For ${people.join(", ")}`);
  if (time) understood.push(`Time said: ${time}`);

  const description = [`Spoken: “${text}”`, time ? `Time mentioned: ${time}` : ""].filter(Boolean).join("\n");

  return {
    title,
    description,
    priority: pr?.p ?? "medium",
    due_date: due,
    assignee_ids: [...ids],
    ambiguous,
    unmatched: [...new Set(unmatched)],
    milestones,
    understood,
  };
}
