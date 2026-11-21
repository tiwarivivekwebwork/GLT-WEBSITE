export function Logo({ light = false, onClick }: { light?: boolean; onClick?: () => void }) {
  return (
    <a className="brand" href="/" onClick={(e) => { if (onClick) { e.preventDefault(); onClick(); } }} aria-label="Global Legal Translations — home">
      {light ? <img src="/logo-mark-white.png" alt="" /> : (
        <>
          <img className="mark-navy" src="/logo-mark-navy.png" alt="" />
          <img className="mark-white" src="/logo-mark-white.png" alt="" />
        </>
      )}
      <span className="brand-text" style={light ? { color: "#fff" } : undefined}>Global Legal<small style={light ? { color: "#b9c6e2" } : undefined}>Translations</small></span>
    </a>
  );
}
