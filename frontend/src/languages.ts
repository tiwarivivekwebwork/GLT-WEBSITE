// Shared language list for the Customer portal's "Translate From" / "Translate To" selectors.
export interface LanguageGroup {
  label: string;
  languages: string[];
}

export const LANGUAGE_GROUPS: LanguageGroup[] = [
  {
    label: "Popular",
    languages: [
      "English",
      "Spanish",
      "French",
      "German",
      "Hindi",
      "Mandarin Chinese",
      "Arabic",
      "Portuguese",
      "Japanese",
      "Russian",
    ],
  },
  {
    label: "European",
    languages: [
      "Italian",
      "Dutch",
      "Ukrainian",
      "Polish",
      "Romanian",
      "Greek",
      "Swedish",
      "Norwegian",
      "Danish",
      "Finnish",
      "Czech",
      "Hungarian",
      "Turkish",
      "Bulgarian",
      "Croatian",
      "Serbian",
      "Slovak",
      "Slovenian",
      "Lithuanian",
      "Latvian",
      "Estonian",
      "Icelandic",
      "Irish",
      "Welsh",
      "Catalan",
      "Basque",
      "Maltese",
      "Albanian",
      "Macedonian",
      "Bosnian",
    ],
  },
  {
    label: "South & Southeast Asian",
    languages: [
      "Bengali",
      "Urdu",
      "Tamil",
      "Telugu",
      "Marathi",
      "Punjabi",
      "Gujarati",
      "Kannada",
      "Malayalam",
      "Odia",
      "Sinhala",
      "Nepali",
      "Vietnamese",
      "Thai",
      "Indonesian",
      "Malay",
      "Filipino (Tagalog)",
      "Khmer",
      "Lao",
      "Burmese",
    ],
  },
  {
    label: "East Asian",
    languages: ["Korean", "Traditional Chinese", "Mongolian"],
  },
  {
    label: "Middle Eastern & Central Asian",
    languages: [
      "Hebrew",
      "Persian (Farsi)",
      "Pashto",
      "Kurdish",
      "Azerbaijani",
      "Georgian",
      "Armenian",
      "Kazakh",
      "Uzbek",
    ],
  },
  {
    label: "African",
    languages: ["Swahili", "Amharic", "Yoruba", "Zulu", "Xhosa", "Hausa", "Somali", "Afrikaans", "Igbo"],
  },
];

export const AUTO_DETECT = "Auto-detect";
export const AUTO_DETECT_LABEL = "🌐 Auto-detect";

export const totalLanguageCount = () => LANGUAGE_GROUPS.reduce((sum, g) => sum + g.languages.length, 0);

// ---------- searchable picker support ----------
const POPULAR_DEFAULT = LANGUAGE_GROUPS[0].languages;
/** Every supported language exactly once, A–Z (the "All languages" list of the picker). */
export const ALL_LANGUAGES: string[] = Array.from(new Set(LANGUAGE_GROUPS.flatMap((g) => g.languages))).sort((a, b) => a.localeCompare(b));
const KNOWN = new Set(ALL_LANGUAGES);

const fold = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();

/** Languages matching what was typed: names that start with it first, then names that contain it ("farsi" finds "Persian (Farsi)"). */
export function searchLanguages(query: string, pool: string[] = ALL_LANGUAGES): string[] {
  const q = fold(query);
  if (!q) return pool;
  const starts: string[] = [], has: string[] = [];
  for (const l of pool) {
    const f = fold(l);
    if (f.startsWith(q) || f.split(/[\s(]+/).some((w) => w.startsWith(q))) starts.push(l);
    else if (f.includes(q)) has.push(l);
  }
  return [...starts, ...has];
}

export interface LanguageLists { recent: string[]; popular: string[]; popularLabel: string; all: string[] }

/** The three sections of the picker. `usage` = names ranked by what customers really translate (from the server); without enough data the built-in list is used. */
export function buildLanguageLists(opts: { usage?: string[]; recent?: string[]; basis?: "usage" | "default"; exclude?: string[] }): LanguageLists {
  const known = (l: string) => KNOWN.has(l);
  const usage = (opts.usage ?? []).filter(known);
  const real = opts.basis === "usage" && usage.length >= 3;
  const popular = real ? [...usage, ...POPULAR_DEFAULT.filter((l) => !usage.includes(l))].slice(0, 10) : POPULAR_DEFAULT;
  const recent = (opts.recent ?? []).filter(known).slice(0, 5);
  return { recent, popular: popular.filter((l) => !recent.includes(l)), popularLabel: real ? "Most used by customers" : "Popular", all: ALL_LANGUAGES };
}
