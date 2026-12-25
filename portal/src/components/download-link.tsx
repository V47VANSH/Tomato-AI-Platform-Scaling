import { buttonLook } from "@/components/button";

/** A table as a file. No Link of Next.js: the browser keeps the page and saves the file. */
export function DownloadLink({ href }: { href: string }) {
  return (
    <a href={href} download className={buttonLook("plain")}>
      Download
    </a>
  );
}
