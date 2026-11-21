import type { IconName } from "./icons";
import type { ProviderType, Role, User } from "./types";

// The three professional user types (they replace the single "Advocate" option).
export const PROVIDERS: { id: ProviderType; label: string; blurb: string; icon: IconName }[] = [
  { id: "certified", label: "Certified Translator", blurb: "Review AI translations and issue certificates of accuracy", icon: "award" },
  { id: "court_certified", label: "Court Certified Translator", blurb: "Certify translations for courts, tribunals and authorities", icon: "scale" },
  { id: "advocate_translator", label: "Advocate Translator", blurb: "Translate and attest documents; use case, lead and drafting tools", icon: "pen" },
];
export type Kind = "customer" | ProviderType;

export const providerLabel = (t?: ProviderType) => PROVIDERS.find((p) => p.id === t)?.label ?? "Advocate Translator";
export const roleOf = (k: Kind): Role => (k === "customer" ? "customer" : "advocate");
export const portalPath = (u: User) => (u.role === "customer" ? "/customer" : "/translator");
