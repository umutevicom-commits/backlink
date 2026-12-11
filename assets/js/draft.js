import { hash32, escRe } from "./util.js";

/* Every template quotes the heading, so no grammatical inflection of the topic is ever needed. */
const T = {
  en: { q: ["“", "”"], open: ["The point you make under {t} is easy to overlook, so it's good to see it spelled out.", "{t} raised a question for me after reading this.", "I especially appreciated how you handled {t} here.", "Thanks for the write-up. {t} is the section I'll come back to."],
    close: ["Do you think this applies equally to people just getting started?", "Have you thought about a follow-up that goes into more detail?", "I'd be curious how this holds up in practice over a longer period.", "Would you change anything about this approach today?"], link: "Related reading: {u}" },
  tr: { q: ["“", "”"], open: ["{t} bölümünde değindiğiniz nokta kolay gözden kaçıyor; açıkça yazmanız iyi olmuş.", "Yazıyı okuduktan sonra {t} kısmı aklımda bir soru bıraktı.", "{t} başlığını ele alış biçiminizi özellikle beğendim.", "Paylaşım için teşekkürler; {t} bölümüne tekrar dönüp bakacağım."],
    close: ["Sizce bu yaklaşım yeni başlayanlar için de aynı şekilde geçerli mi?", "Konuyu daha ayrıntılı ele alan bir devam yazısı düşünür müsünüz?", "Bunun uzun vadede pratikte nasıl sonuç verdiğini merak ediyorum.", "Bugün olsaydınız bu yaklaşımda neyi değiştirirdiniz?"], link: "İlgili okuma: {u}" },
  zh: { q: ["“", "”"], open: ["您在{t}部分提到的观点很容易被忽略，能把它写清楚很有帮助。", "读完文章后，{t}这一部分让我产生了一个疑问。", "我特别欣赏您处理{t}的方式。", "感谢分享，{t}这一节我会再回头细读。"],
    close: ["您认为这对刚入门的人同样适用吗？", "不知道您是否考虑过写一篇更深入的后续文章？", "我很好奇这种做法在长期实践中效果如何。", "如果是现在，您会对这种做法做出哪些调整？"], link: "相关阅读：{u}" },
  es: { q: ["“", "”"], open: ["El punto que planteas en {t} es fácil de pasar por alto, así que es útil verlo explicado.", "Después de leer el artículo, {t} me dejó una pregunta.", "Me gustó especialmente cómo tratas {t}.", "Gracias por compartirlo; volveré a la sección {t}."],
    close: ["¿Crees que esto se aplica igual a quienes están empezando?", "¿Has pensado en una continuación que profundice más?", "Tengo curiosidad por saber cómo funciona esto en la práctica a largo plazo.", "¿Cambiarías algo de este enfoque hoy?"], link: "Lectura relacionada: {u}" },
  de: { q: ["„", "“"], open: ["Der Punkt, den Sie unter {t} machen, geht leicht unter – gut, dass er klar formuliert ist.", "Nach dem Lesen hat mich der Abschnitt {t} zum Nachdenken gebracht.", "Besonders gefallen hat mir, wie Sie {t} behandeln.", "Danke für den Beitrag; zu {t} werde ich noch einmal zurückkommen."],
    close: ["Gilt das Ihrer Meinung nach auch für Einsteiger?", "Haben Sie über eine vertiefende Fortsetzung nachgedacht?", "Mich würde interessieren, wie sich das langfristig in der Praxis bewährt.", "Würden Sie an diesem Ansatz heute etwas ändern?"], link: "Weiterführend: {u}" },
  fr: { q: ["« ", " »"], open: ["Le point que vous soulevez dans {t} passe facilement inaperçu ; il est utile de le voir expliqué.", "Après lecture, la partie {t} m’a laissé une question.", "J’ai particulièrement apprécié votre façon de traiter {t}.", "Merci pour ce partage ; je reviendrai sur la section {t}."],
    close: ["Pensez-vous que cela s’applique aussi aux débutants ?", "Avez-vous envisagé une suite plus détaillée ?", "Je serais curieux de savoir comment cela tient sur la durée.", "Changeriez-vous quelque chose à cette approche aujourd’hui ?"], link: "À lire aussi : {u}" },
  pt: { q: ["“", "”"], open: ["O ponto que você aborda em {t} passa facilmente despercebido, então é bom vê-lo explicado.", "Depois de ler, a parte {t} me deixou com uma dúvida.", "Gostei especialmente da forma como você trata {t}.", "Obrigado por compartilhar; vou voltar à seção {t}."],
    close: ["Você acha que isso vale igualmente para quem está começando?", "Já pensou em uma continuação mais detalhada?", "Fico curioso para saber como isso se comporta na prática a longo prazo.", "Você mudaria alguma coisa nessa abordagem hoje?"], link: "Leitura relacionada: {u}" },
  ru: { q: ["«", "»"], open: ["Мысль в разделе {t} легко упустить, поэтому хорошо, что она изложена ясно.", "После прочтения раздел {t} оставил у меня вопрос.", "Особенно понравилось, как вы раскрываете тему {t}.", "Спасибо за материал; к разделу {t} ещё вернусь."],
    close: ["Как вы думаете, это так же актуально для новичков?", "Не думали о продолжении с более подробным разбором?", "Интересно, как этот подход проявляет себя на практике в долгосрочной перспективе.", "Изменили бы вы что-нибудь в этом подходе сегодня?"], link: "По теме: {u}" },
  ja: { q: ["「", "」"], open: ["{t}で触れられている点は見落とされがちなので、はっきり書いていただけて助かります。", "読み終えたあと、{t}の部分で疑問が一つ浮かびました。", "{t}の扱い方が特に印象に残りました。", "共有ありがとうございます。{t}の節はまた読み返します。"],
    close: ["これは初心者の方にも同じように当てはまると思われますか？", "より詳しく掘り下げた続編をご検討されたことはありますか？", "長期的に見て実際にどうなるのか気になります。", "今であれば、このやり方で何か変えますか？"], link: "関連記事：{u}" },
  id: { q: ["“", "”"], open: ["Poin yang Anda bahas di {t} mudah terlewat, jadi senang melihatnya dijelaskan.", "Setelah membaca, bagian {t} membuat saya punya satu pertanyaan.", "Saya sangat menyukai cara Anda membahas {t}.", "Terima kasih sudah berbagi; saya akan kembali ke bagian {t}."],
    close: ["Menurut Anda, apakah ini berlaku juga untuk pemula?", "Pernahkah Anda terpikir membuat lanjutan yang lebih mendalam?", "Saya penasaran bagaimana hasilnya dalam praktik jangka panjang.", "Apakah ada yang akan Anda ubah dari pendekatan ini sekarang?"], link: "Bacaan terkait: {u}" },
};
export const LOCAL_LANGS = Object.keys(T);
export const hasTemplates = lang => lang in T;
const BAD_HEAD = /comment|reply|yorum|评论|回复|コメント|related|share|subscribe|menu|search|follow|archive|categor|recent|popular|leave|newsletter|navigation|contact|about|abone|ilgili|相关|关于/i;

/** Picks the most specific real heading (falls back to the title). Never invents a topic. */
export function pickTopic(ctx = {}, seed = 0) {
  const heads = (ctx.headings || []).filter(h => h.length >= 4 && h.length <= 70 && !BAD_HEAD.test(h));
  if (heads.length) return heads[seed % heads.length];
  const t = (ctx.title || "").replace(/\s*[|\-–—]\s*[^|\-–—]{2,40}$/, "").trim();   // drop " | Site name"
  return t.length >= 4 ? t.slice(0, 80) : "";
}

export const linkLine = (lang, url) => (T[lang] || T.en).link.replace("{u}", url);

export function localDraft(item, variant = 0) {
  const lang = hasTemplates(item.lang) ? item.lang : "en", tpl = T[lang];
  const h = hash32(item.id), ctx = item.context || {};
  const topic = pickTopic(ctx, h + variant);
  if (!topic) return { text: "", lang, fallback: lang !== item.lang, reason: "no_topic" };
  // Variant rotates deterministically, so "regenerate" always yields a different opener and closer.
  const open = tpl.open[(h + variant) % tpl.open.length], close = tpl.close[((h >>> 8) + variant * 3 + 1) % tpl.close.length];
  const t = tpl.q[0] + topic + tpl.q[1];
  return { text: `${open.replace("{t}", t)} ${close}`, lang, fallback: lang !== item.lang };
}

/* ── link handling: the draft text is the single source of truth ── */
export const hasLink = (text, url) => url && text.includes(url.replace(/^https?:\/\//, ""));
export function setLink(text, on, lang, url) {
  const host = url.replace(/^https?:\/\//, "");
  const base = text.replace(new RegExp("\\n*[^\\n]*" + escRe(host) + "[^\\n]*$"), "").trimEnd();
  return on ? `${base}\n\n${linkLine(lang, url)}` : base;
}
export const stripUrls = s => s.replace(/https?:\/\/\S+|www\.\S+/gi, "").replace(/\s{2,}/g, " ").trim();

/* ── quality gate ── */
const GENERIC = ["great post", "nice post", "good post", "nice article", "great article", "very informative", "keep up the good work", "good job", "harika yazı", "güzel paylaşım", "elinize sağlık", "çok faydalı bir paylaşım", "写得好", "写得很好", "不错的文章", "excelente artículo", "muy interesante", "toller beitrag", "super artikel", "très intéressant", "ótimo post", "отличная статья"];
const CJK = /[\u3040-\u30ff\u4e00-\u9fff]/;
export function tokens(text) {
  const t = text.toLowerCase();
  if (CJK.test(t)) { const cs = [...t.replace(/[^\u3040-\u30ff\u4e00-\u9fff]/g, "")]; return cs.slice(0, -1).map((c, i) => c + cs[i + 1]); }
  return t.match(/[\p{L}\p{N}]+/gu) || [];
}
const grams = (toks, n = 3) => new Set(toks.length < n ? [toks.join(" ")] : toks.slice(0, toks.length - n + 1).map((_, i) => toks.slice(i, i + n).join(" ")));
export function similarity(a, b) {
  const A = grams(tokens(a)), B = grams(tokens(b)); let i = 0;
  for (const x of A) if (B.has(x)) i++;
  const u = A.size + B.size - i; return u ? i / u : 0;
}

/** Returns [{code, level:"error"|"warn"}]. Errors block approval. */
export function checkDraft(text, { url = "", linkPolicy = "unknown", others = [] } = {}) {
  const out = [], s = text.trim(), tk = tokens(s), cjk = CJK.test(s), low = s.toLowerCase();
  if (!s) return [{ code: "empty", level: "error" }];
  if (s.length < (cjk ? 12 : 25)) out.push({ code: "short", level: "warn" });
  if (s.length > (cjk ? 300 : 600)) out.push({ code: "long", level: "warn" });
  if (hasLink(s, url) && linkPolicy === "restricted") out.push({ code: "link_restricted", level: "error" });
  const foreign = s.replace(url, "").match(/https?:\/\/\S+|www\.\S+/gi);
  if (foreign) out.push({ code: "foreign_url", level: "error" });
  if (GENERIC.some(g => low.includes(g))) out.push({ code: "generic", level: "warn" });
  if (tk.length >= 8 && new Set(tk).size / tk.length < (cjk ? 0.4 : 0.65)) out.push({ code: "repetitive", level: "warn" });
  const sim = Math.max(0, ...others.map(o => similarity(s, o)));
  if (sim >= 0.8) out.push({ code: "duplicate", level: "error" }); else if (sim >= 0.5) out.push({ code: "similar", level: "warn" });
  return out;
}
