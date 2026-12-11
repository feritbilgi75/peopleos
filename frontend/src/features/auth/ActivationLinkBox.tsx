import { useId, useState } from "react";
import { Check, Copy } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { activationUrl } from "./activationApi";

function formatWhen(iso: string): string {
  return new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

/**
 * The one-time activation link, shown to HR right after it was made. It cannot be fetched
 * again (only its hash is stored), so the box says so. There is no e-mail delivery.
 */
export function ActivationLinkBox({ path, expiresAt }: { path: string; expiresAt: string }) {
  const id = useId();
  const url = activationUrl(path);
  const [copied, setCopied] = useState(false);
  return (
    <div className="enter flex flex-col gap-2 rounded-md border border-line bg-sunken px-4 py-3">
      <label htmlFor={id} className="t-small font-[550] text-ink">Activation link</label>
      <div className="flex flex-wrap items-center gap-2">
        <input
          id={id}
          readOnly
          value={url}
          onFocus={(e) => e.currentTarget.select()}
          className="min-w-0 flex-1 rounded-sm border border-line bg-surface px-2.5 py-1.5 font-mono t-small text-ink"
          aria-describedby={`${id}-help`}
        />
        <Button
          size="sm"
          variant="secondary"
          onClick={() => {
            void navigator.clipboard?.writeText(url).then(() => setCopied(true));
          }}
        >
          {copied ? <Check aria-hidden className="size-4" /> : <Copy aria-hidden className="size-4" />}
          {copied ? "Copied" : "Copy link"}
        </Button>
      </div>
      <p id={`${id}-help`} className="t-small text-muted">
        Works once, until {formatWhen(expiresAt)}. PeopleOS sends no e-mail: hand the link to the person yourself.
        It is shown only now; if it gets lost, make a new one (the old one then stops working).
      </p>
    </div>
  );
}
