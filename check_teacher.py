
import json
import taverngym

game = taverngym.Game(seed=42)

print("=== DOSTEPNE METODY ===")
for name in dir(game):
    if not name.startswith("_"):
        print(name)

print("\n=== STAN GRY ===")
view = json.loads(game.view(0))
print("Pola:", list(view.keys()))

print("\n=== PIERWSZY RUCH NAUCZYCIELA ===")
for seat in range(game.num_players):
    if game.needs_action(seat):
        action = game.bot_action(seat)
        print("Gracz:", seat)
        print("Akcja:", action)
        print("Nazwa:", taverngym.action_name(action))
        break
