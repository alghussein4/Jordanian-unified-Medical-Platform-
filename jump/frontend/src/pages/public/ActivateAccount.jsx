import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { Button } from "../../components/UI";
import { api } from "../../lib/api";
import { Icon } from "../../components/Icons";

export default function ActivateAccount() {
  const { uidb64, token } = useParams();
  const [state, setState] = useState("loading");
  const [detail, setDetail] = useState("");
  const [pendingApproval, setPendingApproval] = useState(false);

  useEffect(() => {
    api
      .get(`/auth/activate/${uidb64}/${token}`)
      .then(({ data }) => {
        setDetail(data.detail || "Your account has been activated.");
        setPendingApproval(!!data.pending_approval);
        setState("success");
      })
      .catch((ex) => {
        const msg =
          ex?.response?.data?.detail ||
          "This activation link is invalid or has already been used.";
        setDetail(msg);
        setState("error");
      });
  }, [uidb64, token]);

  if (state === "loading") {
    return (
      <div className="max-w-xl mx-auto px-5 py-14 text-center">
        <p className="text-muted">Verifying your email address…</p>
      </div>
    );
  }

  if (state === "error") {
    return (
      <div className="max-w-xl mx-auto px-5 py-14 text-center">
        <div className="inline-flex items-center justify-center w-16 h-16 rounded-full bg-[color-mix(in_oklch,var(--color-danger)_18%,var(--color-surface))] text-[var(--color-danger)] border border-[color-mix(in_oklch,var(--color-danger)_32%,transparent)] mb-5">
          <Icon.Alert />
        </div>
        <h1 className="display text-3xl font-bold">Verification failed</h1>
        <p className="text-muted mt-3">{detail}</p>
        <div className="mt-8 flex flex-wrap justify-center gap-3">
          <Button to="/signup" variant="secondary">Back to sign up</Button>
          <Button to="/login">Go to sign in</Button>
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-xl mx-auto px-5 py-14 text-center">
      <div className="inline-flex items-center justify-center w-16 h-16 rounded-full bg-[color-mix(in_oklch,var(--color-primary)_22%,var(--color-surface))] text-[var(--color-primary)] border border-[color-mix(in_oklch,var(--color-primary)_38%,transparent)] mb-5">
        <Icon.Check />
      </div>
      <h1 className="display text-3xl font-bold">Email verified</h1>
      <p className="text-muted mt-3">{detail}</p>
      {!pendingApproval && (
        <div className="mt-8">
          <Button to="/login">Sign in to JUMP</Button>
        </div>
      )}
    </div>
  );
}
