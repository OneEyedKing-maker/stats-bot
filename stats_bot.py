import discord
from discord import app_commands
from discord.ext import commands
import json
import os
import asyncio
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
STATS_FILE = "stats.json"

# ──────────────────────────────────────────────
# Sauvegarde / Chargement des stats
# ──────────────────────────────────────────────
def load_stats() -> dict:
    if os.path.exists(STATS_FILE):
        with open(STATS_FILE, "r") as f:
            return json.load(f)
    return {}

def save_stats(data: dict):
    with open(STATS_FILE, "w") as f:
        json.dump(data, f, indent=2)

def get_user_stats(data: dict, guild_id: str, user_id: str) -> dict:
    if guild_id not in data:
        data[guild_id] = {}
    if user_id not in data[guild_id]:
        data[guild_id][user_id] = {
            "messages": 0,
            "vocal_seconds": 0,
            "commands": 0,
            "username": "Inconnu"
        }
    return data[guild_id][user_id]

# ──────────────────────────────────────────────
# Suivi des sessions vocales en cours
# ──────────────────────────────────────────────
vocal_sessions: dict[str, datetime] = {}  # user_id -> heure d'entrée

# ──────────────────────────────────────────────
# Bot
# ──────────────────────────────────────────────
intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.voice_states = True

class StatsBot(commands.Bot):
    def __init__(self):
        super().__init__(command_prefix="§", intents=intents)

    async def setup_hook(self):
        await self.tree.sync()
        print("✅ Slash commands synchronisées !")

    async def on_ready(self):
        print(f"✅ {self.user} connecté !")
        await self.change_presence(
            activity=discord.Activity(
                type=discord.ActivityType.watching, name="les stats du serveur 📊"
            )
        )

    # ── Tracker les messages ──
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        data = load_stats()
        guild_id = str(message.guild.id)
        user_id = str(message.author.id)
        stats = get_user_stats(data, guild_id, user_id)
        stats["messages"] += 1
        stats["username"] = message.author.display_name
        save_stats(data)
        await self.process_commands(message)

    # ── Tracker le temps vocal ──
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
        if member.bot:
            return
        user_id = str(member.id)
        guild_id = str(member.guild.id)

        # Entrée en vocal
        if before.channel is None and after.channel is not None:
            vocal_sessions[user_id] = datetime.now()

        # Sortie du vocal
        elif before.channel is not None and after.channel is None:
            if user_id in vocal_sessions:
                duration = (datetime.now() - vocal_sessions.pop(user_id)).total_seconds()
                data = load_stats()
                stats = get_user_stats(data, guild_id, user_id)
                stats["vocal_seconds"] += int(duration)
                stats["username"] = member.display_name
                save_stats(data)

bot = StatsBot()


# ──────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────
def format_vocal(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds}s"
    elif seconds < 3600:
        return f"{seconds // 60}m {seconds % 60}s"
    else:
        h = seconds // 3600
        m = (seconds % 3600) // 60
        return f"{h}h {m}m"

def get_medal(rank: int) -> str:
    medals = ["🥇", "🥈", "🥉"]; return medals[rank] if rank < 3 else f"`#{rank + 1}`"


# ──────────────────────────────────────────────
# Slash Commands
# ──────────────────────────────────────────────

# /top — Classement global
@bot.tree.command(name="top", description="Affiche le classement du serveur")
@app_commands.describe(categorie="Choisir la catégorie du classement")
@app_commands.choices(categorie=[
    app_commands.Choice(name="💬 Messages", value="messages"),
    app_commands.Choice(name="🎙️ Temps vocal", value="vocal"),
    app_commands.Choice(name="⚡ Commandes", value="commands"),
])
async def top_cmd(interaction: discord.Interaction, categorie: app_commands.Choice[str]):
    try:
        data = load_stats()
        guild_id = str(interaction.guild.id)

        if guild_id not in data or not data[guild_id]:
            return await interaction.response.send_message("📭 Aucune stat enregistrée pour l'instant !", ephemeral=True)

        users = data[guild_id]

        if categorie.value == "messages":
            sorted_users = sorted(users.items(), key=lambda x: x[1].get("messages", 0), reverse=True)
            title = "💬 Top Messages"
            def fmt(s): return f"`{s.get('messages', 0)} messages`"
        elif categorie.value == "vocal":
            sorted_users = sorted(users.items(), key=lambda x: x[1].get("vocal_seconds", 0), reverse=True)
            title = "🎙️ Top Temps Vocal"
            def fmt(s): return f"`{format_vocal(s.get('vocal_seconds', 0))}`"
        else:
            sorted_users = sorted(users.items(), key=lambda x: x[1].get("commands", 0), reverse=True)
            title = "⚡ Top Commandes"
            def fmt(s): return f"`{s.get('commands', 0)} commandes`"

        embed = discord.Embed(title=f"📊  {title}", color=0x5865F2)
        lines = []
        for i, (uid, s) in enumerate(sorted_users[:10]):
            medal = get_medal(i)
            name = s.get("username", f"<@{uid}>")
            lines.append(f"{medal} **{name}** — {fmt(s)}")

        embed.description = "\n".join(lines) if lines else "*Aucune donnée*"
        embed.set_footer(text=f"Stats depuis l'ajout du bot • {interaction.guild.name}")
        await interaction.response.send_message(embed=embed)
    except Exception as e:
        print(f"Erreur /top : {e}")
        await interaction.response.send_message(f"❌ Erreur : {e}", ephemeral=True)


# /stats — Stats personnelles
@bot.tree.command(name="stats", description="Affiche tes stats ou celles d'un membre")
@app_commands.describe(membre="Le membre dont tu veux voir les stats (optionnel)")
async def stats_cmd(interaction: discord.Interaction, membre: discord.Member = None):
    target = membre or interaction.user
    data = load_stats()
    guild_id = str(interaction.guild.id)
    user_id = str(target.id)

    stats = get_user_stats(data, guild_id, user_id)

    # Calcul du rang messages
    guild_data = data.get(guild_id, {})
    sorted_msgs = sorted(guild_data.items(), key=lambda x: x[1].get("messages", 0), reverse=True)
    sorted_vocal = sorted(guild_data.items(), key=lambda x: x[1].get("vocal_seconds", 0), reverse=True)
    sorted_cmds = sorted(guild_data.items(), key=lambda x: x[1].get("commands", 0), reverse=True)

    rank_msg = next((i + 1 for i, (uid, _) in enumerate(sorted_msgs) if uid == user_id), "?")
    rank_vocal = next((i + 1 for i, (uid, _) in enumerate(sorted_vocal) if uid == user_id), "?")
    rank_cmd = next((i + 1 for i, (uid, _) in enumerate(sorted_cmds) if uid == user_id), "?")

    embed = discord.Embed(
        title=f"📊  Stats de {target.display_name}",
        color=target.color if target.color.value else 0x5865F2
    )
    embed.set_thumbnail(url=target.display_avatar.url)
    embed.add_field(name="💬 Messages", value=f"`{stats.get('messages', 0)}` (#{rank_msg})", inline=True)
    embed.add_field(name="🎙️ Temps vocal", value=f"`{format_vocal(stats.get('vocal_seconds', 0))}` (#{rank_vocal})", inline=True)
    embed.add_field(name="⚡ Commandes", value=f"`{stats.get('commands', 0)}` (#{rank_cmd})", inline=True)

    # Temps vocal actuel si en vocal
    if str(target.id) in vocal_sessions:
        current = int((datetime.now() - vocal_sessions[str(target.id)]).total_seconds())
        embed.add_field(name="🔴 En vocal depuis", value=f"`{format_vocal(current)}`", inline=False)

    embed.set_footer(text=f"Stats depuis l'ajout du bot • {interaction.guild.name}")
    await interaction.response.send_message(embed=embed)


# Tracker les slash commands utilisées
@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    pass


async def track_command(interaction: discord.Interaction):
    if not interaction.guild:
        return
    data = load_stats()
    guild_id = str(interaction.guild.id)
    user_id = str(interaction.user.id)
    stats = get_user_stats(data, guild_id, user_id)
    stats["commands"] += 1
    stats["username"] = interaction.user.display_name
    save_stats(data)

@bot.listen("on_interaction")
async def on_interaction(interaction: discord.Interaction):
    if interaction.type == discord.InteractionType.application_command:
        if interaction.guild:
            data = load_stats()
            guild_id = str(interaction.guild.id)
            user_id = str(interaction.user.id)
            stats = get_user_stats(data, guild_id, user_id)
            stats["commands"] += 1
            stats["username"] = interaction.user.display_name
            save_stats(data)


# /help_stats
@bot.tree.command(name="help_stats", description="Affiche les commandes du bot de stats")
async def help_stats_cmd(interaction: discord.Interaction):
    embed = discord.Embed(title="📊  Commandes Stats", color=0x5865F2)
    cmds = [
        ("/stats", "Tes stats personnelles"),
        ("/stats @membre", "Stats d'un autre membre"),
        ("/top messages", "Classement des messages"),
        ("/top vocal", "Classement du temps vocal"),
        ("/top commandes", "Classement des commandes"),
    ]
    for cmd, desc in cmds:
        embed.add_field(name=cmd, value=desc, inline=False)
    embed.set_footer(text="Stats Bot • Les stats sont enregistrées depuis l'ajout du bot")
    await interaction.response.send_message(embed=embed, ephemeral=True)


# ──────────────────────────────────────────────
bot.run(TOKEN)