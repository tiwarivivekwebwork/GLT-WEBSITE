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
