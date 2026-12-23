"""Quittly – Start."""
import sys

if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--selbsttest":      # nur für den automatischen Bau
        from app.handybelege import selbsttest
        selbsttest(sys.argv[2])
        sys.exit(0)
    from app.main_window import run
    sys.exit(run())
