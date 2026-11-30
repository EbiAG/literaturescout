import { Link } from "react-router-dom";

/** The Settings tabs a blocked line can point at, by the name it ends with. */
const PAGES: Record<string, string> = {
  General: "/settings/general",
  Feeds: "/settings/feeds",
  Interests: "/settings/interests",
  Ranking: "/settings/ranking",
  "Language model": "/settings/llm",
  Zotero: "/settings/zotero",
  "Notes folder": "/settings/notes-folder",
  Jobs: "/settings/jobs",
};
const LINE = new RegExp(`^(.*\\bin Settings → )(${Object.keys(PAGES).join("|")})(\\.?)$`);

/**
 * A line from the server in the blocked-state form (review R12):
 * "The Paper notes module is off: switch it on in Settings → General."
 * The page's name becomes the link to it; any other line shows as it is.
 */
export function SettingsLine({ text }: { text: string }) {
  const m = LINE.exec(text.trim());
  if (!m) return <>{text}</>;
  return (
    <>
      {m[1]}
      <Link to={PAGES[m[2]]}>{m[2]}</Link>
      {m[3]}
    </>
  );
}
