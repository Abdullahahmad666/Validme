"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Mail, MailCheck, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { fieldA11y, FormField } from "@/components/auth/FormField";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { auth, AuthError } from "@/services/auth";
import type { EmailAddressInfo } from "@/types/auth";

export const emailsKey = ["account-emails"] as const;

/** The pending change, if any: an address that isn't verified and isn't the sign-in (primary) one. */
export function pendingEmail(list: EmailAddressInfo[] | undefined): string | null {
  return list?.find((e) => !e.primary && !e.verified)?.email ?? null;
}

/** allauth answers 401 when an account change needs a fresh password check (ACCOUNT_REAUTHENTICATION_REQUIRED). */
export function needsReauth(e: unknown): boolean {
  return e instanceof AuthError && e.status === 401;
}

/** Confirm it's you: the password again, or a quick Google re-sign-in for accounts without one. */
function ReauthPrompt({ hasPassword, onConfirmed, onCancel }: { hasPassword: boolean; onConfirmed: () => void; onCancel: () => void }) {
  const [password, setPassword] = useState("");
  const confirm = useMutation({ mutationFn: () => auth.reauthenticate(password), onSuccess: onConfirmed });
  const err = confirm.error instanceof AuthError ? (confirm.error.fieldErrors().password ?? confirm.error.message) : confirm.error ? "Couldn't check your password. Please try again." : undefined;
  return (
    <div role="group" aria-labelledby="reauth-h" className="rounded-control border border-border bg-muted/30 p-4">
      <p id="reauth-h" className="flex items-center gap-2 text-sm font-medium">
        <ShieldCheck className="size-4 text-primary" aria-hidden />
        Confirm it&apos;s you to change your sign-in email
      </p>
      {hasPassword ? (
        <form
          noValidate
          className="mt-3 grid gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (password) confirm.mutate();
          }}
        >
          <FormField id="reauth_password" label="Your password" required error={err}>
            <Input type="password" className="h-11" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} autoFocus {...fieldA11y("reauth_password", err)} />
          </FormField>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" className="min-h-11" disabled={!password || confirm.isPending}>
              {confirm.isPending ? "Checking…" : "Confirm and continue"}
            </Button>
            <Button type="button" variant="ghost" className="min-h-11" onClick={onCancel}>
              Cancel
            </Button>
          </div>
        </form>
      ) : (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <p className="w-full text-sm text-muted-foreground">You sign in with Google: confirm there, then come back and try again.</p>
          <Button type="button" className="min-h-11" onClick={() => auth.redirectToProvider("google", `${window.location.origin}/profile`, "reauthenticate")}>
            Confirm with Google
          </Button>
          <Button type="button" variant="ghost" className="min-h-11" onClick={onCancel}>
            Cancel
          </Button>
        </div>
      )}
    </div>
  );
}

/**
 * Sign-in email and changing it. The new address gets a confirmation link and replaces the old one only once it's
 * clicked (allauth change-email flow); until then the old address keeps working, and it's told about the change.
 */
export function AccountEmail({ current, hasPassword }: { current: string; hasPassword: boolean }) {
  const qc = useQueryClient();
  const emails = useQuery({ queryKey: emailsKey, queryFn: auth.emails });
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState("");
  const pending = pendingEmail(emails.data);
  // The action to repeat once the founder has confirmed it's them.
  const [retry, setRetry] = useState<null | (() => void)>(null);

  const change = useMutation({
    mutationFn: () => auth.changeEmail(value.trim()),
    onSuccess: (list) => {
      qc.setQueryData(emailsKey, list);
      setEditing(false);
      setValue("");
    },
    onError: (e) => {
      if (needsReauth(e)) setRetry(() => () => change.mutate());
    },
  });
  const resend = useMutation({
    mutationFn: (email: string) => auth.resendEmailLink(email),
    onSuccess: () => toast.success("Link sent again."),
    onError: (e) => toast.error(e instanceof AuthError ? e.message : "Couldn't send the link. Please try again."),
  });
  const cancel = useMutation({
    mutationFn: (email: string) => auth.cancelEmailChange(email),
    onSuccess: (list) => {
      qc.setQueryData(emailsKey, list);
      toast.success("Email change cancelled.");
    },
    onError: (e, email) => {
      if (needsReauth(e)) setRetry(() => () => cancel.mutate(email));
      else toast.error(e instanceof AuthError ? e.message : "Couldn't cancel. Please try again.");
    },
  });

  const err = needsReauth(change.error)
    ? undefined
    : change.error instanceof AuthError ? (change.error.fieldErrors().email ?? change.error.message) : change.error ? "Couldn't start the change. Please try again." : undefined;
  const same = value.trim().toLowerCase() === current.toLowerCase();

  return (
    <div className="flex flex-col gap-3">
      <FormField id="email" label="Current email">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex h-11 min-w-0 flex-1 items-center gap-2 rounded-lg border border-input bg-muted/40 px-3 text-sm text-muted-foreground">
            <Mail className="size-4 shrink-0" aria-hidden />
            <span id="email" className="truncate">
              {current}
            </span>
          </div>
          {!editing && !pending && (
            <Button type="button" variant="outline" className="min-h-11" onClick={() => setEditing(true)} disabled={emails.isPending}>
              Change email
            </Button>
          )}
        </div>
      </FormField>

      {emails.isPending && <Skeleton className="h-6 w-64" />}

      {retry && (
        <ReauthPrompt
          hasPassword={hasPassword}
          onCancel={() => setRetry(null)}
          onConfirmed={() => {
            const run = retry;
            setRetry(null);
            run();
          }}
        />
      )}

      {pending && (
        <div role="status" className="rounded-control border border-primary/25 bg-primary/[0.05] p-3 text-sm">
          <p className="flex items-start gap-2">
            <MailCheck className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden />
            <span>
              We sent a link to <strong className="font-semibold break-all">{pending}</strong>. Your sign-in email changes once you
              click it; until then, keep using {current}.
            </span>
          </p>
          <div className="mt-2 flex flex-wrap gap-2 pl-6">
            <Button type="button" size="sm" variant="outline" className="min-h-9" disabled={resend.isPending} onClick={() => resend.mutate(pending)}>
              {resend.isPending ? "Sending…" : "Send the link again"}
            </Button>
            <Button type="button" size="sm" variant="ghost" className="min-h-9" disabled={cancel.isPending} onClick={() => cancel.mutate(pending)}>
              {cancel.isPending ? "Cancelling…" : "Cancel change"}
            </Button>
          </div>
        </div>
      )}

      {editing && !pending && (
        <form
          noValidate
          aria-label="Change sign-in email"
          className="grid gap-3 rounded-control border border-border p-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (value.trim() && !same) change.mutate();
          }}
        >
          <FormField
            id="new_email"
            label="New email"
            required
            error={err ?? (same && value ? "That's already your sign-in email." : undefined)}
            hint="We'll send a confirmation link there. Your current address is told about the change."
          >
            <Input
              type="email"
              className="h-11"
              autoComplete="email"
              maxLength={254}
              value={value}
              onChange={(e) => setValue(e.target.value)}
              autoFocus
              {...fieldA11y("new_email", err, true)}
            />
          </FormField>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" className="min-h-11" disabled={change.isPending || !value.trim() || same}>
              {change.isPending ? "Sending…" : "Send confirmation link"}
            </Button>
            <Button
              type="button"
              variant="ghost"
              className="min-h-11"
              onClick={() => {
                setEditing(false);
                setValue("");
                change.reset();
              }}
            >
              Cancel
            </Button>
          </div>
        </form>
      )}
    </div>
  );
}
