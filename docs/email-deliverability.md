# Email deliverability checklist

Use a sending domain you control (for example, `mail.example.com`) and set
`DEFAULT_FROM_EMAIL` to that verified domain. Configure the records supplied by
your SMTP provider before enabling notifications:

1. SPF: publish the provider's `include:` value in the domain's single SPF TXT
   record. Do not publish more than one SPF record.
2. DKIM: publish every selector TXT/CNAME record supplied by the provider.
3. DMARC: start with `v=DMARC1; p=none; rua=mailto:dmarc@example.com`, inspect
   reports, then move to quarantine/reject once aligned SPF or DKIM passes.
4. Verify the domain in the provider dashboard and send a seed test to Gmail,
   Outlook, and a company mailbox.

Never put DNS or SMTP credentials in this repository. Required runtime values
are documented in `.env.example`.
