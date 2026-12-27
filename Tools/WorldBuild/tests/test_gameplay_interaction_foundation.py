from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
PUBLIC = ROOT / "Source" / "RIDGE" / "Public"
PRIVATE = ROOT / "Source" / "RIDGE" / "Private"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class GameplayInteractionFoundationTests(unittest.TestCase):
    def test_interface_defines_shared_world_interaction_contract(self) -> None:
        source = read(PUBLIC / "RidgeInteractableInterface.h")
        self.assertIn("URidgeInteractableInterface", source)
        self.assertIn("CanBeInteractedWith", source)
        self.assertIn("GetInteractionDistance", source)
        self.assertIn("void Interact(AController* InteractingController)", source)
        self.assertIn("BlueprintNativeEvent", source)

    def test_interactable_actor_replicates_availability_and_is_server_mutated(self) -> None:
        header = read(PUBLIC / "RidgeInteractableActor.h")
        source = read(PRIVATE / "RidgeInteractableActor.cpp")
        self.assertIn("bReplicates = true", source)
        self.assertIn("ReplicatedUsing = OnRep_InteractionAvailable", header)
        self.assertIn("DOREPLIFETIME(ARidgeInteractableActor, bInteractionAvailable)", source)
        setter = source.split("void ARidgeInteractableActor::SetInteractionAvailable", 1)[1]
        self.assertIn("!HasAuthority()", setter.split("void ARidgeInteractableActor::OnRep", 1)[0])
        self.assertIn("ReceiveInteraction(InteractingController)", source)

    def test_server_rechecks_target_range_visibility_and_permissions(self) -> None:
        header = read(PUBLIC / "RidgeInteractionComponent.h")
        source = read(PRIVATE / "RidgeInteractionComponent.cpp")
        self.assertIn("UFUNCTION(Server, Reliable)", header)
        server = source.split("void URidgeInteractionComponent::ServerInteract_Implementation", 1)[1]
        self.assertIn("OwnerPawn->HasAuthority()", server)
        self.assertIn("ImplementsInterface", server)
        self.assertIn("GetInteractionDistance", server)
        self.assertIn("DistSquared", server)
        self.assertIn("LineTraceSingleByChannel", server)
        self.assertIn("Execute_CanBeInteractedWith", server)
        self.assertIn("Execute_Interact", server)
        self.assertIn("LastServerInteractionTime", server)

    def test_client_only_selects_target_and_never_executes_interaction(self) -> None:
        source = read(PRIVATE / "RidgeInteractionComponent.cpp")
        client = source.split("bool URidgeInteractionComponent::TryInteract()", 1)[1].split(
            "void URidgeInteractionComponent::ServerInteract_Implementation", 1
        )[0]
        self.assertIn("OwnerPawn->IsLocallyControlled()", client)
        self.assertIn("ServerInteract(TargetActor)", client)
        self.assertNotIn("Execute_Interact", client)
        self.assertNotIn("ReceiveInteraction", client)

    def test_character_owns_component_and_binds_interact_input(self) -> None:
        header = read(PUBLIC / "RidgeCharacter.h")
        source = read(PRIVATE / "RidgeCharacter.cpp")
        self.assertIn("URidgeInteractionComponent", header)
        self.assertIn("CreateDefaultSubobject<URidgeInteractionComponent>", source)
        self.assertIn('BindAction(TEXT("Interact")', source)
        self.assertIn("InteractionComponent->TryInteract()", source)

    def test_component_has_bounded_rate_limit_and_range(self) -> None:
        header = read(PUBLIC / "RidgeInteractionComponent.h")
        source = read(PRIVATE / "RidgeInteractionComponent.cpp")
        self.assertIn('ClampMin = "100.0", ClampMax = "1000.0"', header)
        self.assertIn('ClampMin = "0.1", ClampMax = "1.0"', header)
        self.assertIn("FMath::Clamp(ServerRequestCooldownSeconds, 0.1f, 1.0f)", source)
        self.assertIn("FMath::Min(", source)

    
if __name__ == "__main__":
    unittest.main()
