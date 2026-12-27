#include "RidgeInteractionComponent.h"

#include "RidgeInteractableInterface.h"

#include "Engine/World.h"
#include "GameFramework/Controller.h"
#include "GameFramework/Pawn.h"
#include "GameFramework/PlayerController.h"

URidgeInteractionComponent::URidgeInteractionComponent()
{
    PrimaryComponentTick.bCanEverTick = false;
    SetIsReplicatedByDefault(true);
}

bool URidgeInteractionComponent::TryInteract()
{
    APawn* OwnerPawn = Cast<APawn>(GetOwner());
    if (!OwnerPawn || !OwnerPawn->IsLocallyControlled())
    {
        return false;
    }

    APlayerController* PlayerController = Cast<APlayerController>(OwnerPawn->GetController());
    UWorld* World = GetWorld();
    if (!PlayerController || !World)
    {
        return false;
    }

    FVector ViewLocation;
    FRotator ViewRotation;
    PlayerController->GetPlayerViewPoint(ViewLocation, ViewRotation);

    const float SafeRange = FMath::Clamp(InteractionRange, 100.0f, 1000.0f);
    const FVector TraceEnd = ViewLocation + (ViewRotation.Vector() * SafeRange);
    FCollisionQueryParams QueryParams(SCENE_QUERY_STAT(RidgeClientInteraction), true, OwnerPawn);
    FHitResult Hit;

    if (!World->LineTraceSingleByChannel(Hit, ViewLocation, TraceEnd, ECC_Visibility, QueryParams))
    {
        return false;
    }

    AActor* TargetActor = Hit.GetActor();
    if (!IsValid(TargetActor) ||
        !TargetActor->GetClass()->ImplementsInterface(URidgeInteractableInterface::StaticClass()))
    {
        return false;
    }

    if (OwnerPawn->HasAuthority())
    {
        ServerInteract_Implementation(TargetActor);
    }
    else
    {
        ServerInteract(TargetActor);
    }

    return true;
}

void URidgeInteractionComponent::ServerInteract_Implementation(AActor* TargetActor)
{
    APawn* OwnerPawn = Cast<APawn>(GetOwner());
    APlayerController* PlayerController = OwnerPawn
        ? Cast<APlayerController>(OwnerPawn->GetController())
        : nullptr;
    UWorld* World = GetWorld();

    if (!OwnerPawn || !OwnerPawn->HasAuthority() || !PlayerController || !World ||
        !IsValid(TargetActor) ||
        !TargetActor->GetClass()->ImplementsInterface(URidgeInteractableInterface::StaticClass()))
    {
        return;
    }

    const float Now = World->GetTimeSeconds();
    const float SafeCooldown = FMath::Clamp(ServerRequestCooldownSeconds, 0.1f, 1.0f);
    if ((Now - LastServerInteractionTime) < SafeCooldown)
    {
        return;
    }

    const float RequestedDistance =
        IRidgeInteractableInterface::Execute_GetInteractionDistance(TargetActor);
    const float SafeDistance = FMath::Min(
        FMath::Clamp(InteractionRange, 100.0f, 1000.0f),
        FMath::Clamp(RequestedDistance, 50.0f, 2000.0f));

    if (FVector::DistSquared(OwnerPawn->GetActorLocation(), TargetActor->GetActorLocation()) >
        FMath::Square(SafeDistance))
    {
        return;
    }

    FVector ViewLocation;
    FRotator ViewRotation;
    PlayerController->GetPlayerViewPoint(ViewLocation, ViewRotation);
    const FVector TraceEnd = ViewLocation + (ViewRotation.Vector() * SafeDistance);
    FCollisionQueryParams QueryParams(SCENE_QUERY_STAT(RidgeServerInteraction), true, OwnerPawn);
    FHitResult Hit;

    // A client-supplied target reference is never sufficient authorization.
    if (!World->LineTraceSingleByChannel(Hit, ViewLocation, TraceEnd, ECC_Visibility, QueryParams) ||
        Hit.GetActor() != TargetActor)
    {
        return;
    }

    if (!IRidgeInteractableInterface::Execute_CanBeInteractedWith(TargetActor, PlayerController))
    {
        return;
    }

    LastServerInteractionTime = Now;
    IRidgeInteractableInterface::Execute_Interact(TargetActor, PlayerController);
}
