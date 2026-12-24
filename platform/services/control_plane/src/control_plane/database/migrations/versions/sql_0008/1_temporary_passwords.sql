-- An admin gives a new account a temporary password and tells it to the person, so two people know it. Until it is
-- changed, the account can do nothing else (docs/decisions/0014). The password itself is only at the login service.
ALTER TABLE control.users ADD COLUMN must_change_password boolean NOT NULL DEFAULT false;
