#!/usr/bin/env python3
"""
LeetCode Status Tracker - Terminal-based multi-user LeetCode statistics monitor
"""

import asyncio
import aiohttp
from datetime import datetime, timedelta
from typing import List, Dict, Optional
from rich.console import Console
from rich.table import Table
from rich.live import Live
from rich.panel import Panel
from rich.layout import Layout
from rich import box
from rich.progress import Progress, SpinnerColumn, TextColumn
import sys
import json
import argparse

console = Console()

class LeetCodeTracker:
    BASE_URL = "https://leetcode-api-pied.vercel.app"
    TIMEOUT = 15  # seconds
    
    def __init__(self):
        self.session: Optional[aiohttp.ClientSession] = None
        
    async def __aenter__(self):
        timeout = aiohttp.ClientTimeout(total=self.TIMEOUT)
        self.session = aiohttp.ClientSession(timeout=timeout)
        return self
        
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.session:
            await self.session.close()
    
    async def fetch_user_data(self, username: str) -> Dict:
        """Fetch comprehensive user data from LeetCode API"""
        try:
            # Correct endpoint: /user/{username}
            async with self.session.get(f"{self.BASE_URL}/user/{username}") as response:
                if response.status != 200:
                    error_text = await response.text()
                    return {"error": f"User not found (Status: {response.status})", "username": username}
                
                data = await response.json()
                
            # Fetch recent submissions to determine activity
            submissions_data = await self.fetch_submissions(username)
            
            # Fetch contest data
            contest_data = await self.fetch_contests(username)
            
            return {
                "username": username,
                "profile": data,
                "submissions": submissions_data,
                "contests": contest_data,
                "error": None
            }
            
        except asyncio.TimeoutError:
            return {"error": "Request timeout", "username": username}
        except Exception as e:
            return {"error": str(e), "username": username}
    
    async def fetch_submissions(self, username: str) -> Optional[Dict]:
        """Fetch recent submissions"""
        try:
            async with self.session.get(f"{self.BASE_URL}/user/{username}/submissions?limit=20") as response:
                if response.status == 200:
                    data = await response.json()
                    return data
                return None
        except:
            return None
    
    async def fetch_contests(self, username: str) -> Optional[Dict]:
        """Fetch contest data"""
        try:
            async with self.session.get(f"{self.BASE_URL}/user/{username}/contests") as response:
                if response.status == 200:
                    return await response.json()
                return None
        except:
            return None
    
    async def fetch_all_users(self, usernames: List[str]) -> List[Dict]:
        """Fetch data for all users concurrently"""
        tasks = [self.fetch_user_data(username) for username in usernames]
        return await asyncio.gather(*tasks)

def parse_user_stats(user_data: Dict, debug: bool = False) -> Dict:
    """Parse and organize user statistics"""
    if user_data.get("error"):
        return {
            "username": user_data.get("username", "Unknown"),
            "error": user_data["error"],
            "ranking": "N/A",
            "total_solved": 0,
            "easy": 0,
            "medium": 0,
            "hard": 0,
            "max_streak": 0,
            "is_active": False,
            "last_submission": None,
            "last_problem": "N/A",
            "contest_rating": "N/A",
            "contests_attended": 0
        }
    
    profile = user_data.get("profile", {})
    submissions = user_data.get("submissions", {})
    contests = user_data.get("contests", {})
    
    # Debug: Print what we actually received
    if debug:
        console.print(f"\n[yellow]DEBUG - {user_data['username']} Profile keys:[/yellow] {list(profile.keys())}")
    
    # Extract problem counts - check multiple possible locations
    total_solved = 0
    easy_solved = 0
    medium_solved = 0
    hard_solved = 0
    
    # Try different field structures
    if "totalSolved" in profile:
        total_solved = profile.get("totalSolved", 0)
        easy_solved = profile.get("easySolved", 0)
        medium_solved = profile.get("mediumSolved", 0)
        hard_solved = profile.get("hardSolved", 0)
    elif "submitStats" in profile:
        submit_stats = profile.get("submitStats", {})
        ac_submissions = submit_stats.get("acSubmissionNum", [])
        if len(ac_submissions) > 0:
            total_solved = ac_submissions[0].get("count", 0)
        if len(ac_submissions) > 1:
            easy_solved = ac_submissions[1].get("count", 0)
        if len(ac_submissions) > 2:
            medium_solved = ac_submissions[2].get("count", 0)
        if len(ac_submissions) > 3:
            hard_solved = ac_submissions[3].get("count", 0)
    elif "submitStatsGlobal" in profile:
        stats = profile.get("submitStatsGlobal", {})
        ac_submissions = stats.get("acSubmissionNum", [])
        if len(ac_submissions) > 0:
            total_solved = ac_submissions[0].get("count", 0)
        if len(ac_submissions) > 1:
            easy_solved = ac_submissions[1].get("count", 0)
        if len(ac_submissions) > 2:
            medium_solved = ac_submissions[2].get("count", 0)
        if len(ac_submissions) > 3:
            hard_solved = ac_submissions[3].get("count", 0)
    
    # Extract ranking - check various possible field names and nested structures
    ranking = "N/A"
    
    # Direct fields
    if "ranking" in profile and profile["ranking"] is not None:
        ranking = profile["ranking"]
    elif "rank" in profile and profile["rank"] is not None:
        ranking = profile["rank"]
    # Nested in profile
    elif "profile" in profile:
        nested = profile["profile"]
        if isinstance(nested, dict):
            if "ranking" in nested and nested["ranking"] is not None:
                ranking = nested["ranking"]
            elif "rank" in nested and nested["rank"] is not None:
                ranking = nested["rank"]
    # Check in matchedUser structure (common in LeetCode GraphQL responses)
    elif "matchedUser" in profile:
        matched = profile["matchedUser"]
        if isinstance(matched, dict):
            if "profile" in matched:
                user_profile = matched["profile"]
                if isinstance(user_profile, dict) and "ranking" in user_profile:
                    ranking = user_profile["ranking"]
    
    if debug and ranking == "N/A":
        console.print(f"[yellow]DEBUG - Ranking not found. Checked: ranking, rank, profile.ranking, matchedUser.profile.ranking[/yellow]")
    
    # Extract streak info - PRIORITIZE max streak over current streak
    max_streak = 0
    
    # Priority 1: Look for explicit max streak fields
    if "maxStreak" in profile and profile["maxStreak"]:
        max_streak = profile["maxStreak"]
    elif "longestStreak" in profile and profile["longestStreak"]:
        max_streak = profile["longestStreak"]
    # Priority 2: Check in userCalendar for max streak
    elif "userCalendar" in profile:
        calendar = profile.get("userCalendar", {})
        if isinstance(calendar, dict):
            if "maxStreak" in calendar and calendar["maxStreak"]:
                max_streak = calendar["maxStreak"]
            elif "longestStreak" in calendar and calendar["longestStreak"]:
                max_streak = calendar["longestStreak"]
            elif "streak" in calendar and calendar["streak"]:
                # Sometimes 'streak' refers to max streak
                max_streak = calendar["streak"]
    # Priority 3: Check in matchedUser structure
    elif "matchedUser" in profile:
        matched = profile["matchedUser"]
        if isinstance(matched, dict):
            if "userCalendar" in matched:
                calendar = matched["userCalendar"]
                if isinstance(calendar, dict):
                    if "maxStreak" in calendar and calendar["maxStreak"]:
                        max_streak = calendar["maxStreak"]
                    elif "longestStreak" in calendar and calendar["longestStreak"]:
                        max_streak = calendar["longestStreak"]
                    elif "streak" in calendar and calendar["streak"]:
                        max_streak = calendar["streak"]
    # Priority 4: Fall back to generic streak fields (might be current streak)
    elif "streak" in profile and profile["streak"]:
        max_streak = profile["streak"]
    elif "currentStreak" in profile and profile["currentStreak"]:
        max_streak = profile["currentStreak"]
    
    if debug and max_streak == 0:
        console.print(f"[yellow]DEBUG - Max Streak not found. Checked: maxStreak, longestStreak, userCalendar.maxStreak, userCalendar.longestStreak, userCalendar.streak[/yellow]")
    
    # Determine activity status from submissions
    is_active = False
    last_submission_time = None
    last_problem = "N/A"
    
    if submissions:
        recent_submissions = submissions if isinstance(submissions, list) else submissions.get("submission", [])
        if recent_submissions and len(recent_submissions) > 0:
            latest = recent_submissions[0]
            last_submission_time = latest.get("timestamp")
            title = latest.get("title", "Unknown")
            status = latest.get("statusDisplay", latest.get("status", "Unknown"))
            last_problem = f"{title} ({status})"
            
            # Consider active if submitted in last 7 days
            if last_submission_time:
                try:
                    submit_time = datetime.fromtimestamp(int(last_submission_time))
                    is_active = (datetime.now() - submit_time) < timedelta(days=7)
                except:
                    pass
    
    # Extract contest info
    contest_rating = "N/A"
    contests_attended = 0
    
    if contests:
        # Get rating from userContestRanking
        contest_ranking = contests.get("userContestRanking", {})
        if contest_ranking:
            rating = contest_ranking.get("rating")
            if rating:
                contest_rating = round(rating, 2)
            contests_attended = contest_ranking.get("attendedContestsCount", 0)
    
    return {
        "username": user_data.get("username", "Unknown"),
        "error": None,
        "ranking": ranking if ranking != "N/A" else "N/A",
        "total_solved": total_solved,
        "easy": easy_solved,
        "medium": medium_solved,
        "hard": hard_solved,
        "max_streak": max_streak,
        "is_active": is_active,
        "last_submission": last_submission_time,
        "last_problem": last_problem,
        "contest_rating": contest_rating,
        "contests_attended": contests_attended
    }

def format_time_ago(timestamp):
    """Format timestamp to human-readable time ago"""
    if not timestamp:
        return "Never"
    
    try:
        submit_time = datetime.fromtimestamp(int(timestamp))
        delta = datetime.now() - submit_time
        
        if delta.days > 365:
            return f"{delta.days // 365}y ago"
        elif delta.days > 30:
            return f"{delta.days // 30}mo ago"
        elif delta.days > 0:
            return f"{delta.days}d ago"
        elif delta.seconds > 3600:
            return f"{delta.seconds // 3600}h ago"
        elif delta.seconds > 60:
            return f"{delta.seconds // 60}m ago"
        else:
            return "Just now"
    except:
        return "Unknown"

def create_stats_table(users_stats: List[Dict]) -> Table:
    """Create a rich table with user statistics"""
    table = Table(
        title="🎯 LeetCode Status Tracker",
        box=box.ROUNDED,
        show_header=True,
        header_style="bold magenta",
        title_style="bold cyan",
        row_styles=["", "dim"]
    )
    
    table.add_column("Username", style="cyan", no_wrap=True)
    table.add_column("Rank", justify="right", style="yellow")
    table.add_column("Total", justify="right", style="bold green")
    table.add_column("Easy", justify="right", style="green")
    table.add_column("Medium", justify="right", style="yellow")
    table.add_column("Hard", justify="right", style="red")
    table.add_column("Contest", justify="right", style="blue")
    table.add_column("Contests", justify="right", style="cyan")
    table.add_column("Status", justify="center")
    
    # Sort by total solved (descending)
    users_stats.sort(key=lambda x: x["total_solved"], reverse=True)
    
    for i, stats in enumerate(users_stats):
        if stats["error"]:
            table.add_row(
                stats["username"],
                "[red]ERROR[/red]",
                "[dim]" + stats["error"] + "[/dim]",
                "", "", "", "", "", ""
            )
        else:
            status_icon = "✓" if stats["is_active"] else "✗"
            status_color = "green" if stats["is_active"] else "red"
            time_ago = format_time_ago(stats["last_submission"])
            
            table.add_row(
                stats["username"],
                f"{stats['ranking']:,}" if isinstance(stats['ranking'], int) else str(stats['ranking']),
                str(stats["total_solved"]),
                str(stats["easy"]),
                str(stats["medium"]),
                str(stats["hard"]),
                str(stats["contest_rating"]),
                str(stats["contests_attended"]),
                f"[{status_color}]{status_icon} {time_ago}[/{status_color}]"
            )
            
            # Add separator line between students (except after last one)
            if i < len(users_stats) - 1:
                table.add_row("", "", "", "", "", "", "", "", "", end_section=True)
    
    return table

async def main(usernames: List[str], continuous: bool = False, interval: int = 60, debug: bool = False):
    """Main function to run the tracker"""
    
    console.print(Panel.fit(
        "[bold cyan]LeetCode Status Tracker[/bold cyan]\n"
        f"[dim]Tracking {len(usernames)} user(s)[/dim]" + 
        ("[yellow] (Debug Mode)[/yellow]" if debug else ""),
        border_style="cyan"
    ))
    
    while True:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task("[cyan]Fetching data...", total=None)
            
            async with LeetCodeTracker() as tracker:
                users_data = await tracker.fetch_all_users(usernames)
            
            progress.update(task, completed=True)
        
        # Debug mode: Print raw API response
        if debug:
            for data in users_data:
                if not data.get("error"):
                    console.print(f"\n[yellow]═══ DEBUG: {data['username']} API Response ═══[/yellow]")
                    console.print(f"[yellow]Profile keys:[/yellow] {list(data.get('profile', {}).keys())}")
                    console.print(f"\n[yellow]Full profile data (first 1500 chars):[/yellow]")
                    console.print(json.dumps(data.get('profile', {}), indent=2)[:1500])
                    console.print("[yellow]═══════════════════════════════════════[/yellow]\n")
        
        users_stats = [parse_user_stats(data, debug) for data in users_data]
        
        # Clear screen and display
        if not debug:
            console.clear()
        console.print(create_stats_table(users_stats))
        console.print()
        
        # Add separator line before activity details
        console.print("[dim]" + "─" * 80 + "[/dim]")
        console.print()
        
        # Show recent activity details
        for stats in users_stats:
            if not stats["error"] and stats["last_problem"] != "N/A":
                time_str = format_time_ago(stats["last_submission"])
                console.print(f"[cyan]{stats['username']}[/cyan]: {stats['last_problem']} [dim]({time_str})[/dim]")
        
        if not continuous:
            break
        
        console.print(f"\n[dim]Refreshing in {interval} seconds... (Ctrl+C to exit)[/dim]")
        try:
            await asyncio.sleep(interval)
        except KeyboardInterrupt:
            console.print("\n[yellow]Stopping tracker...[/yellow]")
            break

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="LeetCode Status Tracker")
    parser.add_argument("usernames", nargs="+", help="LeetCode usernames to track")
    parser.add_argument("-c", "--continuous", action="store_true", help="Continuous monitoring mode")
    parser.add_argument("-i", "--interval", type=int, default=60, help="Refresh interval in seconds (default: 60)")
    parser.add_argument("-d", "--debug", action="store_true", help="Enable debug mode to see API response structure")
    
    args = parser.parse_args()
    
    try:
        asyncio.run(main(args.usernames, args.continuous, args.interval, args.debug))
    except KeyboardInterrupt:
        console.print("\n[yellow]Goodbye! 👋[/yellow]")
        sys.exit(0)