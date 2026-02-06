import os, logging, sqlite3
from datetime import datetime, timedelta

import discord
from discord.ext import commands
from discord import app_commands

# ---------- LOGGING ----------
logging.basicConfig(level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("BOT")

# ---------- DATABASE ----------
db = sqlite3.connect("bot.db")
cur = db.cursor()

cur.execute("""CREATE TABLE IF NOT EXISTS config (
    guild_id INTEGER PRIMARY KEY,
    log_channel INTEGER,
    ticket_role INTEGER,
    ticket_category INTEGER
)""")

cur.execute("""CREATE TABLE IF NOT EXISTS tickets (
    channel_id INTEGER,
    owner_id INTEGER
)""")
db.commit()

# ---------- INTENTS ----------
intents = discord.Intents.default()
intents.members = True
intents.message_content = True
intents.guilds = True

bot = commands.Bot(command_prefix="!", intents=intents)

# ---------- READY ----------
@bot.event
async def on_ready():
    await bot.tree.sync()
    log.info(f"Bot online as {bot.user}")

# ---------- EMBED LOG SYSTEM ----------
async def send_log(guild, title, description, color=discord.Color.blurple()):
    cur.execute("SELECT log_channel FROM config WHERE guild_id=?", (guild.id,))
    row = cur.fetchone()
    if not row or not row[0]:
        return

    channel = guild.get_channel(row[0])
    if not channel:
        return

    embed = discord.Embed(
        title=title,
        description=description,
        color=color,
        timestamp=datetime.utcnow()
    )
    embed.set_footer(text="Moderation Log")
    await channel.send(embed=embed)

# ---------- CONFIG ----------
@bot.tree.command(name="setlogs")
@app_commands.checks.has_permissions(administrator=True)
async def setlogs(interaction, channel: discord.TextChannel):
    cur.execute("INSERT OR IGNORE INTO config VALUES (?,?,?,?)",
        (interaction.guild.id, None, None, None))
    cur.execute("UPDATE config SET log_channel=? WHERE guild_id=?",
        (channel.id, interaction.guild.id))
    db.commit()
    await interaction.response.send_message("✅ Log channel set")

@bot.tree.command(name="setticketrole")
@app_commands.checks.has_permissions(administrator=True)
async def setticketrole(interaction, role: discord.Role):
    cur.execute("UPDATE config SET ticket_role=? WHERE guild_id=?",
        (role.id, interaction.guild.id))
    db.commit()
    await interaction.response.send_message("✅ Ticket staff role set")

@bot.tree.command(name="setticketcategory")
@app_commands.checks.has_permissions(administrator=True)
async def setticketcategory(interaction, category: discord.CategoryChannel):
    cur.execute("UPDATE config SET ticket_category=? WHERE guild_id=?",
        (category.id, interaction.guild.id))
    db.commit()
    await interaction.response.send_message("✅ Ticket category set")

# ---------- ADVANCED MODERATION ----------
@bot.tree.command(name="timeout")
@app_commands.checks.has_permissions(moderate_members=True)
async def timeout(interaction, member: discord.Member, minutes: int, reason: str="No reason"):
    until = datetime.utcnow() + timedelta(minutes=minutes)
    await member.timeout(until, reason=reason)
    await interaction.response.send_message("⏳ User timed out")
    await send_log(
        interaction.guild,
        "⏳ Timeout",
        f"**User:** {member}\n**Duration:** {minutes} min\n**Reason:** {reason}",
        discord.Color.orange()
    )

@bot.tree.command(name="kick")
@app_commands.checks.has_permissions(kick_members=True)
async def kick(interaction, member: discord.Member, reason: str="No reason"):
    await member.kick(reason=reason)
    await interaction.response.send_message("👢 User kicked")
    await send_log(
        interaction.guild,
        "👢 Kick",
        f"**User:** {member}\n**Reason:** {reason}",
        discord.Color.red()
    )

@bot.tree.command(name="ban")
@app_commands.checks.has_permissions(ban_members=True)
async def ban(interaction, member: discord.Member, reason: str="No reason"):
    await member.ban(reason=reason)
    await interaction.response.send_message("🔨 User banned")
    await send_log(
        interaction.guild,
        "🔨 Ban",
        f"**User:** {member}\n**Reason:** {reason}",
        discord.Color.dark_red()
    )

@bot.tree.command(name="purge")
@app_commands.checks.has_permissions(manage_messages=True)
async def purge(interaction, amount: int):
    await interaction.channel.purge(limit=amount)
    await interaction.response.send_message("🧹 Messages cleared", ephemeral=True)
    await send_log(
        interaction.guild,
        "🧹 Purge",
        f"**Channel:** {interaction.channel.mention}\n**Amount:** {amount}",
        discord.Color.blue()
    )

# ---------- BUTTON-BASED TICKET UI ----------
class TicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="🎫 Open Ticket", style=discord.ButtonStyle.green)
    async def open_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        cur.execute("SELECT ticket_role, ticket_category FROM config WHERE guild_id=?",
            (interaction.guild.id,))
        row = cur.fetchone()

        if not row or not row[0] or not row[1]:
            return await interaction.response.send_message(
                "❌ Ticket system not configured", ephemeral=True)

        role = interaction.guild.get_role(row[0])
        category = interaction.guild.get_channel(row[1])

        overwrites = {
            interaction.guild.default_role: discord.PermissionOverwrite(read_messages=False),
            interaction.user: discord.PermissionOverwrite(read_messages=True),
            role: discord.PermissionOverwrite(read_messages=True)
        }

        channel = await interaction.guild.create_text_channel(
            f"ticket-{interaction.user.name}",
            overwrites=overwrites,
            category=category
        )

        cur.execute("INSERT INTO tickets VALUES (?,?)",
            (channel.id, interaction.user.id))
        db.commit()

        await channel.send(
            f"🎫 **Ticket opened by {interaction.user.mention}**\n"
            "A staff member will assist you shortly.\n"
            "Use `/close` to close this ticket."
        )

        await interaction.response.send_message(
            f"✅ Ticket created: {channel.mention}", ephemeral=True)

        await send_log(
            interaction.guild,
            "🎫 Ticket Opened",
            f"**User:** {interaction.user}\n**Channel:** {channel.mention}",
            discord.Color.green()
        )

# ---------- SEND TICKET PANEL ----------
@bot.tree.command(name="ticketpanel")
@app_commands.checks.has_permissions(administrator=True)
async def ticketpanel(interaction):
    embed = discord.Embed(
        title="🎫 Support Tickets",
        description="Click the button below to open a support ticket.",
        color=discord.Color.green()
    )
    await interaction.channel.send(embed=embed, view=TicketView())
    await interaction.response.send_message("✅ Ticket panel sent", ephemeral=True)

@bot.tree.command(name="close")
async def close(interaction):
    cur.execute("SELECT owner_id FROM tickets WHERE channel_id=?",
        (interaction.channel.id,))
    row = cur.fetchone()
    if not row:
        return await interaction.response.send_message(
            "❌ Not a ticket channel", ephemeral=True)

    await send_log(
        interaction.guild,
        "🎫 Ticket Closed",
        f"**Channel:** {interaction.channel.name}\n**Closed by:** {interaction.user}",
        discord.Color.orange()
    )
    await interaction.channel.delete()

# ---------- START ----------
TOKEN = os.getenv("TOKEN")
if not TOKEN:
    raise RuntimeError("TOKEN not set")

bot.run(TOKEN)
