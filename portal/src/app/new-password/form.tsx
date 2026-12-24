"use client";

import { Field } from "@/components/field";
import { type Change, Form } from "@/components/form";

export function NewPasswordForm({ change }: { change: Change }) {
  return (
    <Form change={change} submit="Save the password">
      <Field
        label="New password"
        name="password"
        type="password"
        autoComplete="new-password"
        minLength={12}
        maxLength={72}
        hint="At least 12 letters. A few words are easier to remember than signs."
        required
        autoFocus
      />
      <Field label="The same again" name="again" type="password" autoComplete="new-password" required />
    </Form>
  );
}
