import { cn } from "@/lib/utils";

/**
 * The small LiteratureScout mark (branding/README.md, "small
 * mark, 24 px and below"): a page with a scout ant facing up. Drawn in
 * `currentColor` so it follows the theme like text does.
 */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 48 48" fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" aria-hidden className={cn("shrink-0", className)}>
      <path d="M7 4H33L39 10V44H7Z" strokeWidth="3.2" />
      <path d="M33 4V10H39Z" fill="currentColor" strokeWidth="3.2" />
      <g transform="translate(22 27.5) scale(0.64)" fill="currentColor">
        <path d="M2.3 -6.2L6.4 -7.6M2.2 -3L7.6 -4.6M1.9 0.2L7.2 0.2M-2.3 -6.2L-6 -8.4M-2.2 -3L-7.8 -3.4M-1.9 0.2L-6.6 1.8" fill="none" strokeWidth="1.9" />
        <path d="M6.4 -7.6L8.6 -10.4M7.6 -4.6L10.6 -0.8M7.2 0.2L9.4 7.2M-6 -8.4L-7.6 -11.6M-7.8 -3.4L-10.4 1M-6.6 1.8L-8 9" fill="none" strokeWidth="1.6" />
        <path d="M8.6 -10.4L10.4 -12.2M10.6 -0.8L12.2 2.2M9.4 7.2L10.6 11.6M-7.6 -11.6L-9.8 -13.4M-10.4 1L-11.4 4.4M-8 9L-8.6 13.2" fill="none" strokeWidth="1.2" />
        <path d="M2.3 -16L6.6 -15.6M-2.3 -16L-6.6 -15.6" fill="none" strokeWidth="1.7" />
        <path d="M6.6 -15.6L8.4 -19.6L9.4 -23M-6.6 -15.6L-8.4 -19.6L-9.4 -23" fill="none" strokeWidth="1.4" />
        <path d="M9.4 -23L9.7 -25.6M-9.4 -23L-9.7 -25.6" fill="none" strokeWidth="2" />
        <path d="M0 -17.6C3.4 -17.6 4.3 -14.8 3.9 -12.3C3.5 -9.9 1.9 -8.9 0 -8.9C-1.9 -8.9 -3.5 -9.9 -3.9 -12.3C-4.3 -14.8 -3.4 -17.6 0 -17.6Z" stroke="none" />
        <path d="M0 -8.8C2.7 -8.8 3.1 -6.6 2.7 -4.6C2.3 -2.9 1.6 -1.9 1.8 -0.6C2 1 1.2 2.2 0 2.2C-1.2 2.2 -2 1 -1.8 -0.6C-1.6 -1.9 -2.3 -2.9 -2.7 -4.6C-3.1 -6.6 -2.7 -8.8 0 -8.8Z" stroke="none" />
        <ellipse cx="0" cy="3.3" rx="1.5" ry="1.3" stroke="none" />
        <path d="M0 4.3C3.6 4.3 5.6 6.8 5.4 9.8C5.2 13 2.8 16.4 0 17.2C-2.8 16.4 -5.2 13 -5.4 9.8C-5.6 6.8 -3.6 4.3 0 4.3Z" stroke="none" />
      </g>
    </svg>
  );
}
