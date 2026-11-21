import { Icon } from "../icons";
import { useTheme } from "../theme";

// One consistent light / dark switch, used in every header (landing, auth, portals, admin).
export function ThemeToggle({ className = "" }: { className?: string }) {
  const [theme, toggle] = useTheme();
  const next = theme === "dark" ? "light" : "dark";
  return (
    <button type="button" className={`theme-toggle ${className}`.trim()} onClick={toggle} aria-label={`Switch to ${next} mode`} title={`Switch to ${next} mode`}>
      <Icon name={theme === "dark" ? "sun" : "moon"} size={19} />
    </button>
  );
}
