import { cn } from "@/lib/utils";

type LogoProps = {
  className?: string;
};

export default function Logo({ className }: LogoProps) {
  return (
    /* Cognitica AI logo icon */
    <svg
      viewBox="0 0 100 100"
      className={cn(className)}
      aria-label="Cognitica AI"
    >
      <defs>
        <linearGradient id="cognitica-grad" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="#1a3a6e" />
          <stop offset="100%" stopColor="#29abe2" />
        </linearGradient>
      </defs>
      {/* Left-pointing triangle (outline) */}
      <polygon
        points="10,50 45,10 45,30 25,50 45,70 45,90"
        fill="url(#cognitica-grad)"
        opacity="0.95"
      />
      {/* Right-pointing triangle (outline) */}
      <polygon
        points="90,50 55,10 55,30 75,50 55,70 55,90"
        fill="url(#cognitica-grad)"
        opacity="0.85"
      />
    </svg>
  );
}
