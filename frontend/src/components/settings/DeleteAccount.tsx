"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Loader2, Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { AlertDialog } from "radix-ui";
import { useState } from "react";
import { toast } from "sonner";
import { fieldA11y, FormField } from "@/components/auth/FormField";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { sessionKey } from "@/hooks/useSession";
import { api, ApiError } from "@/services/api";

/** What deleting removes, said plainly before anyone confirms. */
export const DELETION_EFFECTS = [
  "Every project, with its reports, evidence, watched competitor pages, Opportunity Radar signals and Validation Lab pages and survey answers",
  "Your research credits and usage history",
  "Your API keys, so the MCP server stops working",
  "An active plan is cancelled now, with no refund for the rest of the period",
] as const;

/**
 * Danger zone: delete the account. Confirms with the password (or, for accounts without one, by typing the email);
 * the server refuses while research is running and revokes a paid plan before deleting anything.
 */
export function DeleteAccount({ email, hasPassword, plan }: { email: string; hasPassword: boolean; plan: string }) {
  const [open, setOpen] = useState(false);
  const [secret, setSecret] = useState("");
  const qc = useQueryClient();
  const router = useRouter();
  const del = useMutation({
    mutationFn: () => api.deleteAccount(hasPassword ? { password: secret } : { confirm_email: secret }),
    onSuccess: () => {
      setOpen(false);
      qc.clear();
      qc.setQueryData(sessionKey, { isAuthenticated: false });
      toast.success("Your account has been deleted.");
      router.replace("/");
    },
  });
  const message = del.error instanceof ApiError ? del.error.message : del.error ? "Couldn't delete your account. Please try again." : null;
  const fieldError = del.error instanceof ApiError && ["wrong_password", "confirm_email"].includes(del.error.code) ? message! : undefined;
  const paid = plan === "founder" || plan === "pro";

  return (
    <section aria-labelledby="delete-h" className="rounded-card border border-destructive/30 bg-card p-5 sm:p-6">
      <h2 id="delete-h" className="flex items-center gap-2 font-semibold text-destructive-text">
        <Trash2 className="size-4" aria-hidden />
        Delete account
      </h2>
      <p className="mt-1 text-sm text-muted-foreground">Permanently deletes your account and everything in it. This can&apos;t be undone.</p>
      <AlertDialog.Root
        open={open}
        onOpenChange={(o) => {
          setOpen(o);
          if (!o) {
            setSecret("");
            del.reset();
          }
        }}
      >
        <AlertDialog.Trigger asChild>
          <Button variant="outline" className="mt-4 min-h-11 border-destructive/40 text-destructive-text hover:bg-destructive/5 hover:text-destructive-text">
            Delete my account
          </Button>
        </AlertDialog.Trigger>
        <AlertDialog.Portal>
          <AlertDialog.Overlay className="fixed inset-0 z-50 bg-navy/40 backdrop-blur-[2px] data-[state=open]:animate-in data-[state=open]:fade-in-0" />
          <AlertDialog.Content className="fixed top-1/2 left-1/2 z-50 max-h-[calc(100dvh-2rem)] w-[calc(100vw-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-2xl border border-border bg-card p-6 shadow-[0_24px_60px_-20px_rgba(23,45,77,0.45)] data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:zoom-in-95">
            <form
              noValidate
              onSubmit={(e) => {
                e.preventDefault();
                if (secret.trim()) del.mutate();
              }}
            >
              <div className="flex items-start gap-3">
                <span className="flex size-10 shrink-0 items-center justify-center rounded-full bg-destructive/10 text-destructive">
                  <AlertTriangle className="size-5" aria-hidden />
                </span>
                <div className="min-w-0">
                  <AlertDialog.Title className="text-lg font-semibold leading-snug">Delete your account?</AlertDialog.Title>
                  <AlertDialog.Description className="mt-2 text-sm leading-relaxed text-muted-foreground">
                    This permanently deletes:
                  </AlertDialog.Description>
                </div>
              </div>
              <ul className="mt-3 list-disc space-y-1 pl-6 text-sm text-muted-foreground">
                {DELETION_EFFECTS.map((e) => (
                  <li key={e} className={e.startsWith("An active plan") && paid ? "font-medium text-foreground" : undefined}>
                    {e}
                  </li>
                ))}
              </ul>
              <div className="mt-5">
                {hasPassword ? (
                  <FormField id="delete_password" label="Your password" required error={fieldError}>
                    <Input
                      type="password"
                      className="h-11"
                      autoComplete="current-password"
                      value={secret}
                      onChange={(e) => setSecret(e.target.value)}
                      {...fieldA11y("delete_password", fieldError)}
                    />
                  </FormField>
                ) : (
                  <FormField id="delete_email" label={`Type ${email} to confirm`} required error={fieldError}>
                    <Input
                      type="email"
                      className="h-11"
                      autoComplete="off"
                      value={secret}
                      onChange={(e) => setSecret(e.target.value)}
                      {...fieldA11y("delete_email", fieldError)}
                    />
                  </FormField>
                )}
              </div>
              {message && !fieldError && (
                <p role="alert" className="mt-4 rounded-control border border-destructive/30 bg-destructive/5 p-3 text-sm text-destructive-text">
                  {message}
                </p>
              )}
              <div className="mt-6 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
                <AlertDialog.Cancel asChild>
                  <Button type="button" variant="outline" className="min-h-11">
                    Keep my account
                  </Button>
                </AlertDialog.Cancel>
                <Button type="submit" variant="destructive" className="min-h-11 bg-destructive text-white hover:bg-destructive/90" disabled={del.isPending || !secret.trim()}>
                  {del.isPending && <Loader2 className="animate-spin" aria-hidden />}
                  {del.isPending ? "Deleting…" : "Delete account"}
                </Button>
              </div>
            </form>
          </AlertDialog.Content>
        </AlertDialog.Portal>
      </AlertDialog.Root>
    </section>
  );
}
