import type { Metadata } from "next";
import Link from "next/link";

import type { TeamPage } from "@/app/teams/[team]/layout";
import { addAccount } from "@/app/teams/[team]/providers/actions";
import { AddressFields, HeadersField, KeyField, KnownModelFields } from "@/app/teams/[team]/providers/fields";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { Field } from "@/components/field";
import { Form } from "@/components/form";
import { NoRight } from "@/components/no-right";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, Rights } from "@/control-plane/frame";
import type { KnownProviders, Team, Vendor } from "@/control-plane/schema";

export const metadata: Metadata = { title: "New provider account" };

type Address = TeamPage & { searchParams: Promise<{ provider?: string }> };

/** First somebody chooses the provider, and then the form knows its address, its models and their prices. */
export default async function NewAccountPage({ params, searchParams }: Address) {
  const { team: id } = await params;
  const { provider } = await searchParams;
  const api = await controlPlane();
  const [{ team, permissions }, known] = await Promise.all([
    readFrame(id),
    look(api.GET("/api/teams/{team_id}/known-providers", { params: { path: { team_id: id } } })),
  ]);
  if (!new Rights(permissions).has("accounts.prepare"))
    return <NoRight needed="Add provider accounts and models, and ask for their approval" />;
  const vendor = known.vendors.find((one) => one.id === provider);
  if (!vendor && provider !== OWN_SERVER && provider !== WEB_SERVICE)
    return <ChooseProvider team={id} vendors={known.vendors} />;
  return <AccountForm team={team} vendor={vendor} known={known} isService={provider === WEB_SERVICE} />;
}

const OWN_SERVER = "own";
const WEB_SERVICE = "web-service";

function ChooseProvider({ team, vendors }: { team: string; vendors: Vendor[] }) {
  const choices = [
    ...vendors.map(({ id, name, models }) => ({ id, name, about: aboutModels(models.length) })),
    { id: WEB_SERVICE, name: "A web service", about: "No model: a search, a map, a messenger" },
    { id: OWN_SERVER, name: "Another server", about: "One of our own, or a provider that is not here" },
  ];
  return (
    <>
      <PageHead title="New provider account" about="Whose models are they? One provider can have several accounts." />
      <ul className="grid grid-cols-[repeat(auto-fill,minmax(13rem,1fr))] gap-3">
        {choices.map(({ id, name, about }) => (
          <li key={id}>
            <Link
              href={`/teams/${team}/providers/new?provider=${id}`}
              prefetch={false}
              className="border-line bg-surface hover:border-accent block h-full rounded-xl border px-4 py-3"
            >
              <span className="font-medium">{name}</span>
              <span className="text-muted block text-xs">{about}</span>
            </Link>
          </li>
        ))}
      </ul>
    </>
  );
}

function aboutModels(number: number): string {
  if (number === 0) return "You name the models yourself";
  return number === 1 ? "1 model with its price" : `${number} models with their prices`;
}

type AccountParts = { team: Team; vendor?: Vendor; known: KnownProviders; isService: boolean };

function AccountForm({ team, vendor, known, isService }: AccountParts) {
  const inFront = team.is_platform ? "" : `${team.slug}-`;
  return (
    <>
      <PageHead
        title={
          vendor ? `New account at ${vendor.name}` : `New account at ${isService ? "a web service" : "another server"}`
        }
        actions={<ButtonLink href={`/teams/${team.id}/providers/new`}>Another provider</ButtonLink>}
      />
      <Card>
        <div className="max-w-2xl">
          <Form change={addAccount.bind(null, team.id, vendor?.id ?? null)} submit="Add the account">
            <Field
              label="Name"
              name="name"
              defaultValue={vendor?.id}
              placeholder="kitchen-server"
              pattern="[a-z0-9]+(-[a-z0-9]+)*"
              title="Small letters, digits and single dashes, like kitchen-server"
              maxLength={60}
              hint={`Callers write it in front of a ${isService ? "call" : "model"}: ${inFront}NAME/${isService ? "CALL" : "MODEL"}. It stays as it is.`}
              required
            />
            <AddressFields vendor={vendor} isService={isService} />
            <KeyField
              hint={`Sent as “Authorization: Bearer …”. It is kept encrypted, and nobody can read it again. Empty: the server needs no key.`}
            />
            {vendor && (
              <p className="text-muted -mt-2 text-xs">
                <a href={vendor.key_page} target="_blank" rel="noreferrer" className="underline underline-offset-2">
                  Where {vendor.name} gives you a key
                </a>
              </p>
            )}
            <HeadersField
              hint={
                isService
                  ? "Sent with every call, one on each line, and kept like the key. For a service that wants its key in a header of its own, like “X-Api-Key: …”."
                  : "Sent with every request, one on each line. Kept like the key. Most servers need none."
              }
            />
            {vendor && vendor.models.length > 0 && (
              <>
                <KnownModelFields models={vendor.models} rate={Number(known.usd_inr_rate)} />
                <p className="text-muted -mt-2 text-xs">
                  Prices are from a public list, with ₹{Number(known.usd_inr_rate)} for a dollar. Please compare them
                  with{" "}
                  <a href={vendor.price_page} target="_blank" rel="noreferrer" className="underline underline-offset-2">
                    what {vendor.name} says
                  </a>
                  .
                </p>
              </>
            )}
          </Form>
        </div>
      </Card>
    </>
  );
}
