from twitchio.ext import commands


class GeneralCommands(commands.Component):
    @commands.command()
    @commands.cooldown(rate=1, per=5, key=commands.BucketType.channel)
    async def ping(self, ctx: commands.Context) -> None:
        """Check that the bot is running."""
        await ctx.reply("Pong!")
