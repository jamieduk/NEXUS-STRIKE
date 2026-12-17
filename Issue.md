3D Python ModernGL shooter game

Project Location /home/jay/Documents/Scripts/AI/Opencode/Projects/DESKTOP-APPS/Games/PYTHON/3D-ModernGL/

i tried playing a game of domination and this happened...

./run.sh 
Traceback (most recent call last):
  File "/home/jay/Documents/Scripts/AI/Opencode/Projects/DESKTOP-APPS/Games/PYTHON/3D-ModernGL/main.py", line 63, in <module>
    raise SystemExit(main())
                     ~~~~^^
  File "/home/jay/Documents/Scripts/AI/Opencode/Projects/DESKTOP-APPS/Games/PYTHON/3D-ModernGL/main.py", line 53, in main
    game.run()
    ~~~~~~~~^^
  File "/home/jay/Documents/Scripts/AI/Opencode/Projects/DESKTOP-APPS/Games/PYTHON/3D-ModernGL/nexus/game.py", line 1026, in run
    self._render(dt)
    ~~~~~~~~~~~~^^^^
  File "/home/jay/Documents/Scripts/AI/Opencode/Projects/DESKTOP-APPS/Games/PYTHON/3D-ModernGL/nexus/game.py", line 1001, in _render
    self.ui.render(self.ui_surface, self)
    ~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/jay/Documents/Scripts/AI/Opencode/Projects/DESKTOP-APPS/Games/PYTHON/3D-ModernGL/nexus/ui.py", line 22, in render
    draw_hud(surface, app, self)
    ~~~~~~~~^^^^^^^^^^^^^^^^^^^^
  File "/home/jay/Documents/Scripts/AI/Opencode/Projects/DESKTOP-APPS/Games/PYTHON/3D-ModernGL/nexus/hud.py", line 34, in draw_hud
    _draw_player_hud(surf, app, ui, cur, rects[i], split, i)
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/jay/Documents/Scripts/AI/Opencode/Projects/DESKTOP-APPS/Games/PYTHON/3D-ModernGL/nexus/hud.py", line 136, in _draw_player_hud
    pygame.draw.rect(surf, _rgba(col, 220), box, width=2, border_radius=6)
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
ValueError: invalid color argument
jay@jnetreloadedagain:~/Documents/Scripts/AI/Opencode/Projects/DESKTOP-APPS/Games/PYTHON/3D-ModernGL$ 

Also I want this to be able to be played online aswel as lan network so i need ipv6 ip to be selected from Online / multiplayer settings and i need to know the port to use, also a domain name instead of an ip would be nice too, (i use cloudflare and could make a route for the game give all required instructions for this).

Also I have changed run.sh to start.sh can you fix the error and issues above?


