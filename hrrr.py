"""Keep the original HRRR extraction command and Python entry points available."""
from albany_hrrr_archive import collect, dictionary, main

__all__ = ["collect", "dictionary"]

if __name__ == "__main__":
    main()
