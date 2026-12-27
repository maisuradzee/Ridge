#include "RidgeInteractableActor.h"

#include "Components/BoxComponent.h"
#include "Components/SceneComponent.h"
#include "GameFramework/Controller.h"
#include "Net/UnrealNetwork.h"

ARidgeInteractableActor::ARidgeInteractableActor()
{
    bReplicates = true;
    SetReplicateMovement(false);
    NetUpdateFrequency = 5.0f;

    SceneRoot = CreateDefaultSubobject<USceneComponent>(TEXT("SceneRoot"));
    SetRootComponent(SceneRoot);

    InteractionBounds = CreateDefaultSubobject<UBoxComponent>(TEXT("InteractionBounds"));
    InteractionBounds->SetupAttachment(SceneRoot);
    InteractionBounds->SetBoxExtent(FVector(65.0f, 65.0f, 90.0f));
    InteractionBounds->SetCollisionEnabled(ECollisionEnabled::QueryOnly);
    InteractionBounds->SetCollisionObjectType(ECC_WorldDynamic);
    InteractionBounds->SetCollisionResponseToAllChannels(ECR_Ignore);
    InteractionBounds->SetCollisionResponseToChannel(ECC_Visibility, ECR_Block);
    InteractionBounds->SetGenerateOverlapEvents(false);
    InteractionBounds->SetCanEverAffectNavigation(false);
}

bool ARidgeInteractableActor::CanBeInteractedWith_Implementation(AController* InteractingController) const
{
    return IsValid(InteractingController) && !IsActorBeingDestroyed() && bInteractionAvailable;
}

float ARidgeInteractableActor::GetInteractionDistance_Implementation() const
{
    return FMath::Clamp(InteractionDistance, 50.0f, 2000.0f);
}

void ARidgeInteractableActor::Interact_Implementation(AController* InteractingController)
{
    if (!HasAuthority() || !CanBeInteractedWith_Implementation(InteractingController))
    {
        return;
    }

    if (bSingleUse)
    {
        SetInteractionAvailable(false);
    }

    ReceiveInteraction(InteractingController);
}

void ARidgeInteractableActor::SetInteractionAvailable(bool bNewAvailable)
{
    if (!HasAuthority() || bInteractionAvailable == bNewAvailable)
    {
        return;
    }

    bInteractionAvailable = bNewAvailable;
    ForceNetUpdate();
    ReceiveAvailabilityChanged(bInteractionAvailable);
}

void ARidgeInteractableActor::OnRep_InteractionAvailable()
{
    ReceiveAvailabilityChanged(bInteractionAvailable);
}

void ARidgeInteractableActor::GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const
{
    Super::GetLifetimeReplicatedProps(OutLifetimeProps);
    DOREPLIFETIME(ARidgeInteractableActor, bInteractionAvailable);
}
