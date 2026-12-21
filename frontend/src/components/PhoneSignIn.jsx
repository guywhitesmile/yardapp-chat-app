import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useSignIn, useSignUp } from "@clerk/react";
import { Btn, inputCls } from "@/components/Shell";
import { cn } from "@/lib/utils";

const RESEND_SECONDS = 30;  // every code is a billed text message: never sent unless the person taps
const COUNTRIES = [["+353", "Ireland"], ["+44", "UK"], ["+33", "France"], ["+1", "USA / Canada"], ["+61", "Australia"], ["+64", "New Zealand"],
  ["+27", "South Africa"], ["+91", "India"], ["+48", "Poland"], ["+370", "Lithuania"], ["+40", "Romania"], ["+55", "Brazil"]];

// "087 123 4567" with +353 -> +353871234567; a number typed with its own +country code is used as typed
export const toE164 = (cc, raw) => {
  const s = raw.replace(/[^\d+]/g, "");
  if (s.startsWith("+")) return s;
  if (s.startsWith("00")) return `+${s.slice(2)}`;
  return `${cc}${s.replace(/^0+/, "")}`;
};
const errText = (error, fallback) => error?.errors?.[0]?.longMessage || error?.errors?.[0]?.message || fallback;

function PhoneStep({ cc, setCc, number, setNumber, busy, onNext }) {
  return (
    <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); onNext(); }}>
      <h1 className="text-2xl font-bold" data-testid="phone-signin-title">Sign in with your mobile</h1>
      <p className="text-sm text-[#6b7280]">We'll text you a 6-digit code. No password needed.</p>
      <div className="flex gap-2">
        <select className={cn(inputCls, "w-36 shrink-0")} value={cc} onChange={(e) => setCc(e.target.value)} aria-label="Country code" data-testid="phone-country">
          {COUNTRIES.map(([c, n]) => <option key={c + n} value={c}>{n} {c}</option>)}
        </select>
        <input className={cn(inputCls, "flex-1 min-w-0")} type="tel" inputMode="tel" autoComplete="tel-national" placeholder="087 123 4567" value={number}
          onChange={(e) => setNumber(e.target.value)} aria-label="Mobile number" data-testid="phone-input" />
      </div>
      <Btn className="w-full" disabled={busy || number.replace(/\D/g, "").length < 6} data-testid="phone-continue-btn">{busy ? "Please wait…" : "Continue"}</Btn>
    </form>
  );
}

function NameStep({ first, setFirst, last, setLast, busy, onNext, onBack }) {
  return (
    <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); onNext(); }}>
      <h1 className="text-2xl font-bold" data-testid="phone-name-title">New to YardApp</h1>
      <p className="text-sm text-[#6b7280]">Your name is shown on every message and record you send.</p>
      <input className={inputCls} autoComplete="given-name" placeholder="First name" value={first} onChange={(e) => setFirst(e.target.value)} aria-label="First name" data-testid="signup-first-name" />
      <input className={inputCls} autoComplete="family-name" placeholder="Last name" value={last} onChange={(e) => setLast(e.target.value)} aria-label="Last name" data-testid="signup-last-name" />
      <Btn className="w-full" disabled={busy || !first.trim() || !last.trim()} data-testid="signup-send-code-btn">{busy ? "Sending…" : "Text me a code"}</Btn>
      <button type="button" className="text-sm underline w-full" onClick={onBack} data-testid="signup-back-btn">Use another number</button>
    </form>
  );
}

function CodeStep({ phone, code, setCode, busy, resendIn, onVerify, onResend, onBack }) {
  return (
    <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); onVerify(); }}>
      <h1 className="text-2xl font-bold">Enter your code</h1>
      <p className="text-sm text-[#6b7280]">Sent by text to {phone}</p>
      <input className={`${inputCls} tracking-[0.4em] text-center text-lg`} inputMode="numeric" autoComplete="one-time-code" maxLength={6} placeholder="123456"
        value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} aria-label="Code" data-testid="code-input" />
      <Btn className="w-full" disabled={busy || code.length < 6} data-testid="verify-code-btn">{busy ? "Checking…" : "Sign in"}</Btn>
      <button type="button" className="text-sm underline w-full disabled:opacity-50" disabled={busy || resendIn > 0} onClick={onResend} data-testid="resend-code-btn">
        {resendIn > 0 ? `Send a new code in ${resendIn}s` : "Send a new code"}
      </button>
      <button type="button" className="text-sm underline w-full" onClick={onBack} data-testid="code-back-btn">Use another number</button>
    </form>
  );
}

export function PhoneSignIn() {
  const nav = useNavigate();
  const { signIn, fetchStatus } = useSignIn();
  const { signUp } = useSignUp();
  const [cc, setCc] = useState("+353");
  const [number, setNumber] = useState("");
  const [first, setFirst] = useState("");
  const [last, setLast] = useState("");
  const [code, setCode] = useState("");
  const [step, setStep] = useState("phone");  // phone | name | sign-in-code | sign-up-code
  const [msg, setMsg] = useState("");
  const [resendIn, setResendIn] = useState(0);
  const busy = fetchStatus === "fetching";
  const phone = toE164(cc, number);
  const home = () => nav("/", { replace: true });

  useEffect(() => {
    if (resendIn <= 0) return undefined;
    const t = setTimeout(() => setResendIn((s) => s - 1), 1000);
    return () => clearTimeout(t);
  }, [resendIn]);

  const start = async () => {
    setMsg("");
    const { error } = await signIn.create({ identifier: phone });
    if (!error) {
      const sent = await signIn.phoneCode.sendCode({ phoneNumber: phone });
      if (sent.error) return setMsg(errText(sent.error, "Could not send a code to that number."));
      setResendIn(RESEND_SECONDS); setCode("");
      return setStep("sign-in-code");
    }
    if (error.errors?.[0]?.code === "form_identifier_not_found") return setStep("name");  // a new number: ask for the name first
    setMsg(errText(error, "Check the number and try again."));
  };
  const register = async () => {
    setMsg("");
    const up = await signUp.create({ phoneNumber: phone, unsafeMetadata: { first_name: first.trim(), last_name: last.trim() } });
    if (up.error) return setMsg(errText(up.error, "Could not start registration."));
    const sent = await signUp.verifications.sendPhoneCode();
    if (sent.error) return setMsg(errText(sent.error, "Could not send a code to that number."));
    setResendIn(RESEND_SECONDS); setCode("");
    setStep("sign-up-code");
  };
  const resend = async () => {
    if (resendIn > 0 || busy) return;
    setMsg("");
    const { error } = step === "sign-in-code" ? await signIn.phoneCode.sendCode({ phoneNumber: phone }) : await signUp.verifications.sendPhoneCode();
    if (error) return setMsg(errText(error, "Could not send a new code yet. Try again shortly."));
    setResendIn(RESEND_SECONDS);
  };
  const verify = async () => {
    setMsg("");
    if (step === "sign-in-code") {
      const { error } = await signIn.phoneCode.verifyCode({ code });
      if (error) return setMsg("That code is not right. Try again.");
      if (signIn.status === "complete") await signIn.finalize({ navigate: home });
      return;
    }
    const { error } = await signUp.verifications.verifyPhoneCode({ code });
    if (error) return setMsg("That code is not right. Try again.");
    if (signUp.status === "complete") await signUp.finalize({ navigate: home });
    else setMsg("Registration could not be completed. Please ask an administrator.");
  };
  const back = async () => { await signIn.reset(); setCode(""); setResendIn(0); setMsg(""); setStep("phone"); };

  return (
    <div className="w-full max-w-sm space-y-4" data-testid="phone-signin">
      {step === "phone" && <PhoneStep {...{ cc, setCc, number, setNumber, busy }} onNext={start} />}
      {step === "name" && <NameStep {...{ first, setFirst, last, setLast, busy }} onNext={register} onBack={back} />}
      {step.endsWith("code") && <CodeStep {...{ phone, code, setCode, busy, resendIn }} onVerify={verify} onResend={resend} onBack={back} />}
      {msg && <p className="text-sm text-[#991b1b]" role="alert" data-testid="phone-signin-error">{msg}</p>}
      <p className="text-xs text-center text-[#6b7280]">Office or administrator with an email login? <Link className="underline" to="/sign-in" data-testid="email-signin-link">Sign in with email</Link></p>
    </div>
  );
}
