# Host Ecclesia on Amazon Web Services (AWS)

This guide puts Ecclesia on **Amazon Lightsail**, AWS's simple servers with a fixed monthly price. It uses the same one-step setup script as the Oracle guide, [`install.sh`](install.sh). It installs both apps, the PostgreSQL database, HTTPS and nightly backups. Then [Moving your records to AWS](#moving-your-records-to-aws) brings everything across from your Oracle server or from Render.

It takes about 30 minutes. You need an email address, a phone and a debit or credit card.

**Cost:** the 2 GB Lightsail server is USD 12 a month and the 1 GB one is USD 7. Lightsail offers the first 3 months free on these plans for new Lightsail users; the price and any free months are shown on the plan before you create it. The 1 GB server is enough for one small church: the setup script adds swap space so everything fits. Choose 2 GB for several churches or a busy office.

## 1. Create an AWS account

1. Go to https://aws.amazon.com and choose **Create an AWS account**.
2. Fill in your email, a password and your contact details, verify your card, and confirm your phone number.
3. If AWS asks you to choose a **Free plan** or a **Paid plan**, choose **Paid plan**. Lightsail's free months come with it, and the sign-up credits still apply.
4. For support, choose **Basic support (free)**.

## 2. Create the server

Open https://lightsail.aws.amazon.com and choose **Create instance**.

1. **Instance location:** choose **Change AWS Region** and pick one close to your church. Lightsail has no region in Africa yet; for Kenya, **Mumbai** or a European region (**Frankfurt**, **Paris**, **London**, **Ireland**) works well.
2. **Platform:** **Linux/Unix**.
3. **Blueprint:** **Operating System (OS) only** → **Ubuntu 24.04 LTS**.
4. Leave **Add launch script** empty. You will run the script yourself in step 5, once the server has its permanent address.
5. **Network type:** **Dual-stack** (IPv4 and IPv6). The free web addresses need IPv4.
6. **Size:** the **2 GB** plan (USD 12) or the **1 GB** plan (USD 7).
7. **Name:** `ecclesia`. Then choose **Create instance**.

Wait about a minute until the server shows **Running**.

## 3. Give it a permanent address (static IP)

A Lightsail server gets a new public IP address every time it is stopped and started, and the free web addresses are made from the IP. A static IP stays the same, and it is free while it is attached to a server.

1. Open the `ecclesia` instance → **Networking** tab → **Attach static IP** (or, from the Lightsail home page, **Networking** → **Create static IP**).
2. Choose the `ecclesia` instance, name the IP `ecclesia-ip` and choose **Create** (or **Attach**).
3. Note the new **Public IPv4 address**, for example `13.234.10.20`.

If you ever delete the server, also delete the static IP: an IP that isn't attached to anything is charged.

## 4. Open the web ports

On the instance's **Networking** tab, under **IPv4 Firewall**:

1. Check that **SSH** (22) and **HTTP** (80) are listed. They are there by default.
2. Choose **Add rule**, pick the application **HTTPS** (443) and choose **Create**.
3. Do the same under **IPv6 Firewall** if it is shown.

## 5. Install Ecclesia

1. On the instance's page, choose **Connect using SSH**. A terminal opens in your browser.
2. Download the setup script:
   `curl -fsSL https://raw.githubusercontent.com/pizzatechies/churchapp/main/deploy/install.sh -o install.sh`
3. Change the lines at the top: `nano install.sh`. They are explained in [step 2 of the Oracle guide](ORACLE.md#2-prepare-the-setup-script). At least change `CHURCH_NAME` and `ADMIN_PASSWORD`. Save and close with **Ctrl+O**, **Enter**, **Ctrl+X**.
4. Run it: `sudo bash install.sh`. It takes 10 to 15 minutes and ends by printing your addresses. Keep the window open while it runs.

If the window disconnects, choose **Connect using SSH** again and run `sudo bash install.sh` again. It picks up where it stopped and keeps what is already set up.

To paste into the SSH window, press **Ctrl+Shift+V** or right-click. If that doesn't work, use the clipboard icon at the bottom right of the window: paste your text there, then right-click in the terminal.

## 6. Open Ecclesia

With the static IP `13.234.10.20`, your addresses are:

- **Ecclesia Admin** (church office): `https://admin.13-234-10-20.sslip.io`
- **Ecclesia Connect** (members): `https://members.13-234-10-20.sslip.io`
- **Super admin console** (all churches, plans and payments): `https://admin.13-234-10-20.sslip.io/platform/`

Sign in with the username and password from the script. If you're moving an existing church, do that now (below) before staff start entering anything on the new server.

## Moving your records to AWS

Moving replaces the records on the AWS server with the ones you bring. A backup of what was there is kept first in `/opt/ecclesia-backups`. Pick a quiet time and ask the office not to enter anything on the old server while you move: anything entered after the copy is made stays behind.

### From your Oracle server (or any server set up with install.sh)

This copies every church's records, the uploaded files (receipts, sermons), and the file storage, email and M-Pesa settings.

1. **On the old server**, log in (for Oracle, see [Already created the server without the script?](ORACLE.md#already-created-the-server-without-the-script)) and run:
   `cd /opt/ecclesia && sudo git pull && sudo bash deploy/move-out.sh`
   It packs everything into one locked package and prints **one line** that starts with `cd /opt/ecclesia && sudo bash deploy/move-in.sh 'https://`. Copy the whole line. Keep it private: it holds the key to the package.
2. **On the AWS server** (**Connect using SSH**), paste the line and press **Enter**. It downloads the package, unlocks it and puts everything in place in a few minutes. When it says **Done**, the move is finished.
3. **Sign in** to the AWS addresses with the same usernames and passwords as on the old server. That includes the administrator: if you used the same administrator name on both servers, the password is now the old server's one.

The link works for 3 hours, then the package is deleted from the old server. To delete it sooner, run `sudo bash deploy/move-out.sh --stop` on the old server. If the link has expired, run `move-out.sh` again for a new line.

### From Render

1. In Render, open the database (**ecclesia-db**) → **Connect** → **External** and copy the **External Database URL**. Don't send it by email or chat.
2. On the AWS server, run it with the URL in single quotes:
   `cd /opt/ecclesia && sudo bash deploy/move-in.sh 'postgres://...'`

Render's free database expires 30 days after it was created. After that, Render keeps it for 14 more days but you can't open it, then deletes it. If yours has expired, upgrade it to a paid plan on Render to open it again. Then move, and delete it on Render afterwards.

Uploaded files on Render are kept in your file storage (such as Cloudflare R2), not in the database. Copy the same `S3_...` settings from Render's *Environment* page into `/opt/ecclesia/.env` on the server (`sudo nano /opt/ecclesia/.env`). Then run `cd /opt/ecclesia && sudo docker compose up -d`.

### After moving

- **Apps:** on Android, enter the new members address in Ecclesia Connect. On Windows, enter the new admin address in Ecclesia Admin. On iPhone, add the new members address to the Home Screen.
- **M-Pesa:** in Ecclesia Admin, open **Bank accounts**, open the M-Pesa account's link page and choose **Register again** (with the church's Daraja keys). Safaricom then sends payments to the new address.
- **Your own domain:** point it at the static IP, put it in `ADMIN_DOMAIN` and `MEMBERS_DOMAIN` in `install.sh`, and run `sudo bash install.sh` again.
- **The old server:** keep it for a week in case anything was missed, then delete it. On Oracle: **Instances** → `ecclesia` → **Terminate**.

## Churches' own web addresses

Churches on a plan with own web addresses (such as Kingdom) can open Ecclesia at an address on their own domain, for example `members.gracechapel.org`, once they have subscribed.

1. In the super admin console, open the church, and under **Addresses** type the address. Choose whether it opens the **Members app** or the **Office app**, then click **Add address**.
2. The church adds one DNS record where its domain is managed: type **A**, name `members` (or whatever they chose), pointing to this server's IP. The console shows the IP.
3. Within a few minutes of the record working, the server sets up HTTPS by itself. The address then shows **Active** in the console and on the church's *Subscription* page.

If it stays on **Waiting for DNS**, the console says what's wrong (for example "Points to 185.187.170.215": the record points somewhere else). To see the server's last check: `sudo cat /var/log/ecclesia-domains.log`.

A server set up before this feature needs `sudo bash install.sh` run once more, to install the job that does step 3.

## Good to know

- **Budget alert:** in the AWS console, open **Billing and Cost Management** → **Budgets** → **Create budget** → **Monthly cost budget**. Set, say, USD 15, so AWS emails you if the bill goes higher than expected.
- **Backups:** the server saves a copy of the database every night at 02:30 and keeps 14 days of them in `/opt/ecclesia-backups`. For a copy of the whole server, turn on **Automatic snapshots** on the instance's **Snapshots** tab. Snapshots cost a little per GB each month.
- **Updates:** connect and run `cd /opt/ecclesia && sudo git pull && sudo docker compose up -d --build`.
- **A bigger server later:** make a snapshot, then choose **Create new instance** from it with a bigger plan. Move the static IP to the new server.

## EC2 instead of Lightsail

The same script works on an **EC2** server with **Ubuntu 24.04**. New AWS accounts can use some small servers (such as `t3.small` or `t4g.small`) on the free plan for up to 6 months, paid from the sign-up credits.

1. When you launch the server, allow **HTTP** and **HTTPS** traffic from the internet.
2. Before installing, give the server an **Elastic IP**: **EC2** → **Elastic IPs** → **Allocate**, then **Associate** it with the server.
3. **Connect** (EC2 Instance Connect) and follow step 5.

Public IPv4 addresses on EC2 are charged by the hour once the free period or credits run out. Lightsail includes the address in its monthly price.

## If something doesn't work

- **The page doesn't open:** check the HTTPS rule in step 4. If you attached the static IP after running the script, run `sudo bash install.sh` again: it follows the new address.
- **See what the setup did:** `sudo tail -50 /var/log/ecclesia-install.log`. For a move: `sudo tail -50 /var/log/ecclesia-move.log`.
- **"The package could not be unlocked":** copy the whole line again, including the key at the end. If more than 3 hours have passed, run `move-out.sh` on the old server again.
- **Undo a move:** the records that were on the server before the move are saved in `/opt/ecclesia-backups` (`ls /opt/ecclesia-backups` lists them). To put them back, run `cd /opt/ecclesia && sudo bash deploy/move-in.sh /opt/ecclesia-backups/before-move-<date>.sql.gz` with the file's name. The nightly backups there can be restored the same way.

Need help? info@pizzatechnologies.co.ke · +254 747 354 677 (call or WhatsApp)
