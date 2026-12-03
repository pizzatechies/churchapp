# Host Ecclesia free on Oracle Cloud

Oracle Cloud's "Always Free" plan includes a Linux server that is large enough for Ecclesia: both apps, the PostgreSQL database and the sermon files. The setup script in this folder, [`install.sh`](install.sh), installs everything by itself while the server starts. You only click through Oracle's website.

It takes about 30 minutes. You need an email address and a debit or credit card; Oracle uses the card to verify you and does not charge for Always Free resources.

## 1. Create an Oracle Cloud account

1. Go to https://www.oracle.com/cloud/free/ and choose **Start for free**.
2. Fill in your details and verify your card.
3. **Home region:** choose one close to your church, for example *South Africa Central (Johannesburg)*. Always Free servers can only be created in your home region, and it can't be changed later.

Wait for the email saying your account is ready (sometimes up to an hour).

## 2. Prepare the setup script

Open [`install.sh`](install.sh) in a text editor (Notepad is fine) and change the lines at the top:

| Line | What to put |
|---|---|
| `CHURCH_NAME` | Your church's name. It also makes the church's own address: *LifeSource Church* becomes `/church/lifesource/` |
| `CHURCH_COUNTRY` | `KE` for Kenya, or your two-letter country code |
| `ADMIN_USERNAME` | The administrator's login name. It signs in to the church and to the super admin console |
| `ADMIN_PASSWORD` | **Change this.** At least 8 characters: letters, numbers and `. _ ! @ % + = , : -` |
| `ADMIN_EMAIL` | Where the administrator's "forgot password" emails go |
| `ADMIN_DOMAIN`, `MEMBERS_DOMAIN` | Leave empty to get free addresses. If you own a domain, put e.g. `admin.yourchurch.org` and `members.yourchurch.org`, and point both at the server's IP address once you know it |
| `DEMO` | `'yes'` only for a public demo server with the sample church |

Keep the single quotes around each value.

## 3. Create the server

In the Oracle Cloud console, open the menu (☰) → **Compute** → **Instances** → **Create instance**.

1. **Name:** `ecclesia`.
2. **Image and shape** → **Edit**:
   - **Change image** → **Ubuntu** → **Canonical Ubuntu 24.04** → Select.
   - **Change shape** → **Ampere** → **VM.Standard.A1.Flex**, with **2 OCPUs** and **12 GB memory** (it is labelled *Always Free-eligible*) → Select.
3. **Networking:** keep *Create new virtual cloud network* and *Create new public subnet*, and make sure **Assign a public IPv4 address** is on.
4. **Add SSH keys:** choose **Generate a key pair for me** and click **Save private key**. Keep this file safe: it is how you (or a technician) can log in to the server.
5. **Boot volume:** leave the default.
6. Open **Show advanced options** → **Management** → **Initialization script** → **Paste cloud-init script**, and paste the whole of your edited `install.sh`.
7. Click **Create**.

If Oracle says **"Out of capacity"**, Oracle has run out of free Ampere servers in your region for now. Try 1 OCPU and 6 GB memory, try again later, or upgrade the account to *Pay As You Go* (Always Free resources stay free; set a budget alert under *Billing → Budgets*).

Still no luck? Use Oracle's other Always Free shape: **Change shape → Specialty and previous generation → VM.Standard.E2.1.Micro** (1 GB memory), with the image **Canonical Ubuntu 24.04** (not the aarch64 one). The setup script notices the small server and adds swap space and runs fewer workers, so Ecclesia fits. It is slower, and the first setup can take 30 minutes; move to an Ampere server when one is available.

## 4. Open the web ports

Oracle blocks web traffic until you allow it. The setup script opens the server's own firewall, but you also need to open Oracle's.

1. On the instance's page, under **Primary VNIC**, click the **Subnet** link.
2. Open **Security** (or **Security Lists**) → **Default Security List for ...** → **Add Ingress Rules**.
3. Add a rule: **Source CIDR** `0.0.0.0/0`, **IP Protocol** TCP, **Destination Port Range** `80`. Save.
4. Add a second rule the same way with port `443`.

## 5. Open Ecclesia

Wait 10 to 15 minutes after creating the server. Then copy the **Public IP address** from the instance's page and open `http://<that IP>/` in a browser. It shows your two addresses, which look like this for the IP 141.147.10.20:

- **Ecclesia Admin** (church office): `https://admin.141-147-10-20.sslip.io`
- **Ecclesia Connect** (members): `https://members.141-147-10-20.sslip.io`
- **Super admin console** (all churches, plans and payments): `https://admin.141-147-10-20.sslip.io/platform/`

Open the Admin address and sign in with the username and password from the script. Then follow *First steps in Ecclesia Admin* in [QUICKSTART.md](../QUICKSTART.md).

Your first church opens at the plain Admin address and also at `/church/<its name>/`, for example `https://admin.141-147-10-20.sslip.io/church/lifesource/`. Churches you add later in the super admin console each get their own `/church/<name>/` address, with their own logins and records.

**The apps:** on Android, enter the members address in Ecclesia Connect. On Windows, enter the admin address in Ecclesia Admin. On iPhone, open the members address in Safari, tap Share, then *Add to Home Screen*.

## Already created the server without the script?

If the server is running but you didn't paste the script in step 3.6 (or you're not sure), run it yourself. It is safe to run more than once.

1. **Log in to the server.** Either:
   - On your computer (Windows PowerShell, Mac or Linux Terminal), from the folder with the private key you saved in step 3.4:
     `ssh -i <your key file> ubuntu@<server's public IP>`
   - Or in the Oracle console: click the **Cloud Shell** icon (`>_`, top right), upload the key file with the Cloud Shell menu (⚙ → **Upload**), then run
     `chmod 600 <your key file>` and `ssh -i <your key file> ubuntu@<server's public IP>`
2. **Download the script:**
   `curl -fsSL https://raw.githubusercontent.com/pizzatechies/churchapp/main/deploy/install.sh -o install.sh`
3. **Change the lines at the top** as in step 2: `nano install.sh`, edit, then **Ctrl+O**, **Enter**, **Ctrl+X** to save and close.
4. **Run it:** `sudo bash install.sh`. It takes 10 to 15 minutes and ends by printing your addresses.

Then open the web ports (step 4) if you haven't yet.

## Moving from Render

If Ecclesia already runs on Render and you want to keep its records (churches, members, giving, logins and passwords):

1. Set up the Oracle server as above and check that it opens.
2. In Render, open the database (**ecclesia-db**) → **Connect** → **External**, and copy the **External Database URL**. Treat it like a password: don't send it by email or chat.
3. Log in to the Oracle server (as in *Already created the server* above) and run, with the URL in single quotes:
   `cd /opt/ecclesia && sudo bash deploy/move-in.sh 'postgres://...'`
4. When it says **Done**, sign in to the Oracle addresses with the same usernames and passwords as on Render.

The script first saves a copy of what was on the Oracle server in `/opt/ecclesia-backups`, then replaces it with Render's records. The login from `install.sh` also keeps working for the super admin console.

**Uploaded files** (receipts, sermons) aren't in the database. If Render used file storage such as Cloudflare R2, copy the same `S3_...` settings from Render's *Environment* page into `/opt/ecclesia/.env` on the server (`sudo nano /opt/ecclesia/.env`), then run `cd /opt/ecclesia && sudo docker compose up -d`.

**M-Pesa:** once the church uses the Oracle addresses, open **Bank accounts** in Ecclesia Admin, open the M-Pesa account's link page and choose **Register again** (with the church's Daraja keys), so Safaricom sends payments to the new address.

Render's free database expires 30 days after it was created. After that, Render keeps it for 14 more days but you can't open it, then deletes it. If yours has expired, upgrade it to a paid plan on Render to open it again. Then move, and delete it on Render afterwards.

## Moving to another server (for example AWS)

To move everything from this Oracle server to a new one, run `cd /opt/ecclesia && sudo git pull && sudo bash deploy/move-out.sh` here. It prints one line to run on the new server. [AWS.md](AWS.md#moving-your-records-to-aws) explains it step by step.

## Churches' own web addresses

Churches on a plan with own web addresses (such as Kingdom) can open Ecclesia at an address on their own domain, for example `members.gracechapel.org`, once they have subscribed.

1. In the super admin console, open the church, and under **Addresses** type the address. Choose whether it opens the **Members app** or the **Office app**, then click **Add address**.
2. The church adds one DNS record where its domain is managed: type **A**, name `members` (or whatever they chose), pointing to this server's IP. The console shows the IP.
3. Within a few minutes of the record working, the server sets up HTTPS by itself. The address then shows **Active** in the console and on the church's *Subscription* page.

If it stays on **Waiting for DNS**, the console says what's wrong (for example "Points to 185.187.170.215": the record points somewhere else). To see the server's last check: `sudo cat /var/log/ecclesia-domains.log`.

A server set up before this feature needs `sudo bash install.sh` run once more, to install the job that does step 3.

## Good to know

- **Backups:** the server saves a copy of the database every night at 02:30 and keeps 14 days of them in `/opt/ecclesia-backups`. Also download a backup from *Settings → Backup* now and then and keep it somewhere else.
- **Updates:** log in to the server and run `cd /opt/ecclesia && sudo git pull && sudo docker compose up -d --build`.
- **Idle servers:** Oracle can stop Always Free servers it considers idle. If that happens, start it again from the console; Ecclesia starts by itself. Upgrading the account to *Pay As You Go* stops this, and Always Free resources stay free.
- **Free addresses:** the `sslip.io` addresses are a free public service that turns the server's IP into a web address. Oracle keeps the server's public IP while the server exists, even when it is stopped and started, but a new server gets a new IP and so new addresses. For a permanent setup, a domain of your own (for example a `.co.ke` or `.org`) looks more professional and doesn't change if the server's IP does. To move to a domain later, point it at the server, put it in `ADMIN_DOMAIN` and `MEMBERS_DOMAIN` and run the script again.

## If something doesn't work

- **The page doesn't open after 20 minutes:** check both ingress rules in step 4, and that you are using the **public** IP (the private one, starting `10.`, only works inside Oracle). If it still doesn't open, the script may not have run: see *Already created the server without the script?*
- **Lost the administrator password:** log in to the server and run `cd /opt/ecclesia && sudo docker compose exec admin python manage.py changepassword <username>` for the super admin console, or reset any church login from the console's church page.
- **See what the setup did:** log in with your SSH key (`ssh -i <your key file> ubuntu@<server IP>`), then run `sudo tail -50 /var/log/ecclesia-install.log`. A wrong password format, for example, is reported there.
- **Run the setup again** (it keeps an existing database and settings): `sudo bash /var/lib/cloud/instance/user-data.txt`

Need help? info@pizzatechnologies.co.ke · +254 747 354 677 (call or WhatsApp)
