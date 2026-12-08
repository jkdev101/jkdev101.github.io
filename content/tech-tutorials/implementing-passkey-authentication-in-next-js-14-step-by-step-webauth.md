---
title: 'Implementing Passkey Authentication in Next.js 14: Step-by-Step WebAuthn Guide'
description: Learn how to build a secure, passwordless authentication flow using WebAuthn
  passkeys, SimpleWebAuthn, and the Next.js 14 App Router.
category: tech-tutorials
date: '2026-12-08'
tags:
- nextjs
- webauthn
- passkeys
- authentication
- typescript
---

# Implementing Passkey Authentication in Next.js 14: Step-by-Step WebAuthn Guide

Passkeys leverage the **WebAuthn standard** to replace traditional passwords with cryptographic key pairs bound to hardware devices (such as Touch ID, Face ID, or YubiKeys). Passkeys eliminate phishing risks, credential stuffing, and friction during login.

In this practical guide, we will implement full passwordless registration and login in **Next.js 14 (App Router)** using TypeScript and `@simplewebauthn`.

---

## Core Architecture: How WebAuthn Works

WebAuthn uses asymmetric public-key cryptography. The browser communicates directly with the operating system's authenticator.

```
┌──────────┐                 ┌──────────┐                 ┌──────────────┐
│  Server  │                 │  Client  │                 │ Authenticator│
└────┬─────┘                 └────┬─────┘                 └──────┬───────┘
     │ 1. Request Challenge       │                              │
     ├───────────────────────────>│                              │
     │                            │ 2. Call navigator.credentials│
     │                            ├─────────────────────────────>│
     │                            │                              │ 3. Prompt User
     │                            │                              │    (Biometric)
     │                            │ 4. Signed Challenge Response │
     │                            │<─────────────────────────────┤
     │ 5. Verify & Save Public Key│                              │
     │<───────────────────────────┤                              │
```

1. **Challenge Generation**: The server generates a unique cryptographic challenge to prevent replay attacks.
2. **Credential Creation/Attestation**: The authenticator generates a new public/private key pair, stores the private key securely, and signs the challenge.
3. **Verification**: The server receives the signed response, verifies it using the public key, and establishes a session.

---

## Prerequisites

- Node.js 18.x or higher
- Basic understanding of Next.js App Router and Server Actions / API Routes
- Local SSL or `localhost` (WebAuthn requires a Secure Context)

---

## Step 1: Installing Dependencies

Install the official `@simplewebauthn` packages for browser and server runtime support:

```bash
npm install @simplewebauthn/browser @simplewebauthn/server
```

---

## Step 2: Defining the Data Model

Your application needs to store user details and their associated passkey public keys. Here is an example TypeScript schema representing your database model:

```typescript
// types/auth.ts
export interface User {
  id: string;
  email: string;
  currentChallenge?: string;
}

export interface PasskeyCredential {
  id: string; // Base64URL string credential ID
  publicKey: Uint8Array; // Raw public key bytes
  userId: string;
  counter: number; // Signature counter to prevent replay attacks
  transports?: AuthenticatorTransport[];
}
```

*Note: In production, store credentials in PostgreSQL, MongoDB, or your preferred database.* 

---

## Step 3: Server Configuration & Constants

Define Relying Party (RP) configuration constants used across your server routes:

```typescript
// lib/auth-config.ts
export const RP_NAME = "My Next.js Application";
export const RP_ID = process.env.NODE_ENV === "production" ? "example.com" : "localhost";
export const ORIGIN = process.env.NODE_ENV === "production" ? "https://example.com" : "http://localhost:3000";
```

---

## Step 4: Building the Registration Flow

### 1. Server Endpoint: Generate Registration Options

Create an API route at `app/api/auth/register-options/route.ts` that generates the WebAuthn challenge.

```typescript
import { NextResponse } from "next/server";
import { generateRegistrationOptions } from "@simplewebauthn/server";
import { RP_ID, RP_NAME } from "@/lib/auth-config";
import { db } from "@/lib/db"; // Mock DB instance

export async function POST(req: Request) {
  const { email } = await req.json();
  const user = await db.getUserByEmail(email) || await db.createUser(email);

  const userPasskeys = await db.getPasskeysByUserId(user.id);

  const options = await generateRegistrationOptions({
    rpName: RP_NAME,
    rpID: RP_ID,
    userID: new TextEncoder().encode(user.id),
    userName: user.email,
    attestationType: "none",
    excludeCredentials: userPasskeys.map((passkey) => ({
      id: passkey.id,
      transports: passkey.transports,
    })),
    authenticatorSelection: {
      residentKey: "preferred",
      userVerification: "preferred",
      authenticatorAttachment: "platform",
    },
  });

  // Save challenge temporarily to verify in step 2
  await db.updateUserChallenge(user.id, options.challenge);

  return NextResponse.json(options);
}
```

### 2. Server Endpoint: Verify Registration

Create `app/api/auth/verify-registration/route.ts` to validate the client response.

```typescript
import { NextResponse } from "next/server";
import { verifyRegistrationResponse } from "@simplewebauthn/server";
import { RP_ID, ORIGIN } from "@/lib/auth-config";
import { db } from "@/lib/db";

export async function POST(req: Request) {
  const { email, body } = await req.json();
  const user = await db.getUserByEmail(email);

  if (!user || !user.currentChallenge) {
    return NextResponse.json({ error: "Challenge not found" }, { status: 400 });
  }

  const verification = await verifyRegistrationResponse({
    response: body,
    expectedChallenge: user.currentChallenge,
    expectedOrigin: ORIGIN,
    expectedRPID: RP_ID,
  });

  const { verified, registrationInfo } = verification;

  if (verified && registrationInfo) {
    const { credential } = registrationInfo;
    
    await db.savePasskey({
      id: credential.id,
      publicKey: credential.publicKey,
      counter: credential.counter,
      userId: user.id,
      transports: body.response.transports,
    });

    await db.clearUserChallenge(user.id);
    return NextResponse.json({ success: true });
  }

  return NextResponse.json({ error: "Verification failed" }, { status: 400 });
}
```

---

## Step 5: Building the Authentication Flow

### 1. Server Endpoint: Generate Authentication Options

Create `app/api/auth/login-options/route.ts`:

```typescript
import { NextResponse } from "next/server";
import { generateAuthenticationOptions } from "@simplewebauthn/server";
import { RP_ID } from "@/lib/auth-config";
import { db } from "@/lib/db";

export async function POST(req: Request) {
  const { email } = await req.json();
  const user = await db.getUserByEmail(email);
  
  if (!user) {
    return NextResponse.json({ error: "User does not exist" }, { status: 404 });
  }

  const userPasskeys = await db.getPasskeysByUserId(user.id);

  const options = await generateAuthenticationOptions({
    rpID: RP_ID,
    allowCredentials: userPasskeys.map((pk) => ({
      id: pk.id,
      transports: pk.transports,
    })),
    userVerification: "preferred",
  });

  await db.updateUserChallenge(user.id, options.challenge);

  return NextResponse.json(options);
}
```

### 2. Server Endpoint: Verify Authentication

Create `app/api/auth/verify-login/route.ts`:

```typescript
import { NextResponse } from "next/server";
import { verifyAuthenticationResponse } from "@simplewebauthn/server";
import { RP_ID, ORIGIN } from "@/lib/auth-config";
import { db } from "@/lib/db";

export async function POST(req: Request) {
  const { email, body } = await req.json();
  const user = await db.getUserByEmail(email);
  const passkey = await db.getPasskeyById(body.id);

  if (!user || !user.currentChallenge || !passkey) {
    return NextResponse.json({ error: "Invalid payload" }, { status: 400 });
  }

  const verification = await verifyAuthenticationResponse({
    response: body,
    expectedChallenge: user.currentChallenge,
    expectedOrigin: ORIGIN,
    expectedRPID: RP_ID,
    credential: {
      id: passkey.id,
      publicKey: passkey.publicKey,
      counter: passkey.counter,
    },
  });

  if (verification.verified) {
    // Update signature counter in DB to prevent replay attacks
    await db.updatePasskeyCounter(passkey.id, verification.authenticationInfo.newCounter);
    await db.clearUserChallenge(user.id);

    // TODO: Issue Session Cookie / JWT here
    return NextResponse.json({ success: true });
  }

  return NextResponse.json({ error: "Authentication failed" }, { status: 400 });
}
```

---

## Step 6: Client-Side Implementation

Create a client component `components/AuthForm.tsx` to handle user actions.

```tsx
"use client";

import { useState } from "react";
import { startRegistration, startAuthentication } from "@simplewebauthn/browser";

export default function AuthForm() {
  const [email, setEmail] = useState("");
  const [status, setStatus] = useState("");

  const handleRegister = async () => {
    setStatus("Registering...");
    try {
      // 1. Fetch Options
      const resOptions = await fetch("/api/auth/register-options", {
        method: "POST",
        body: JSON.stringify({ email }),
      });
      const options = await resOptions.json();

      // 2. Trigger Browser Passkey Modal
      const registrationResult = await startRegistration({ optionsJSON: options });

      // 3. Verify Server-Side
      const resVerify = await fetch("/api/auth/verify-registration", {
        method: "POST",
        body: JSON.stringify({ email, body: registrationResult }),
      });
      const outcome = await resVerify.json();

      if (outcome.success) setStatus("Registration Successful!");
      else setStatus("Registration Failed.");
    } catch (err: any) {
      setStatus(`Error: ${err.message}`);
    }
  };

  const handleLogin = async () => {
    setStatus("Authenticating...");
    try {
      // 1. Fetch Options
      const resOptions = await fetch("/api/auth/login-options", {
        method: "POST",
        body: JSON.stringify({ email }),
      });
      const options = await resOptions.json();

      // 2. Trigger Browser Prompt
      const loginResult = await startAuthentication({ optionsJSON: options });

      // 3. Verify Response
      const resVerify = await fetch("/api/auth/verify-login", {
        method: "POST",
        body: JSON.stringify({ email, body: loginResult }),
      });
      const outcome = await resVerify.json();

      if (outcome.success) setStatus("Login Successful!");
      else setStatus("Login Failed.");
    } catch (err: any) {
      setStatus(`Error: ${err.message}`);
    }
  };

  return (
    <div style={{ maxWidth: 400, margin: "40px auto", display: "flex", flexDirection: "column", gap: 12 }}>
      <h2>Passkey Authentication</h2>
      <input
        type="email"
        placeholder="enter email"
        value={email}
        onChange={(e) => setEmail(e.target.value)}
        style={{ padding: 8 }}
      />
      <button onClick={handleRegister} style={{ padding: 10 }}>Register Passkey</button>
      <button onClick={handleLogin} style={{ padding: 10 }}>Login with Passkey</button>
      {status && <p>{status}</p>}
    </div>
  );
}
```

---

## Authentication Architecture Comparison

| Feature | Passkeys (WebAuthn) | Passwords + 2FA | Magic Links |
| :--- | :--- | :--- | :--- |
| **Phishing Resistance** | 100% (Domain Bound) | Moderate to Low | Low (Subject to email interception) |
| **User Friction** | Low (Biometrics) | High (Typing passwords & TOTP) | Medium (Requires switching to email) |
| **Credential Sync** | Native (iCloud Keychain, Google) | Manual (Password Managers) | N/A |
| **Replay Attack Defense** | Hardware Counter & Unique Challenge | Limited | Time-based Expiration |

---

## Security Best Practices

1. **Always Verify `RP_ID` and `ORIGIN`**: The `RP_ID` must strictly match your site's root domain (`example.com`). Browser extensions and phishing sites cannot spoof WebAuthn origins.
2. **Store and Enforce Counter Increments**: Always save the returned signature counter upon login verification. If a presented counter is *less than or equal to* the stored counter, flag the credential as compromised.
3. **Provide Fallback Mechanisms**: Users can lose devices. Always provide alternative authentication mechanisms (like magic links or recovery codes) to bind new authenticators to an existing user profile.

---

## Frequently Asked Questions

### Can I test WebAuthn locally over HTTP?
WebAuthn works on `localhost` over plain HTTP for development. However, for remote testing or staging environments, a valid HTTPS connection is strictly enforced by modern browsers.

### What happens if a user loses their device?
Passkeys stored in Apple iCloud Keychain, Google Password Manager, or 1Password sync automatically across a user's devices. If an un-synced hardware token (like a YubiKey) is lost, users must rely on account recovery processes (e.g., fallback recovery keys or admin reset).

### Is WebAuthn supported on all browsers?
Yes. WebAuthn is supported natively across modern versions of Chrome, Safari, Firefox, and Edge on iOS, macOS, Android, Windows, and Linux.
