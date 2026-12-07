#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "RidgeInteractableInterface.h"
#include "RidgeInteractableActor.generated.h"

class UBoxComponent;
class USceneComponent;

/** Blueprint-extensible replicated base. ReceiveInteraction runs on the server only. */
UCLASS(Blueprintable)
class RIDGE_API ARidgeInteractableActor : public AActor, public IRidgeInteractableInterface
{
    GENERATED_BODY()

public:
    ARidgeInteractableActor();

    UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "RIDGE|Interaction")
    TObjectPtr<USceneComponent> SceneRoot;

    UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "RIDGE|Interaction")
    TObjectPtr<UBoxComponent> InteractionBounds;

    UPROPERTY(EditInstanceOnly, BlueprintReadOnly, Category = "RIDGE|Interaction")
    FName InteractionId;

    UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "RIDGE|Interaction")
    FText InteractionLabel;

    UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "RIDGE|Interaction", meta = (ClampMin = "50.0", ClampMax = "2000.0"))
    float InteractionDistance = 300.0f;

    UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "RIDGE|Interaction")
    bool bSingleUse = false;

    UPROPERTY(ReplicatedUsing = OnRep_InteractionAvailable, VisibleAnywhere, BlueprintReadOnly, Category = "RIDGE|Interaction")
    bool bInteractionAvailable = true;

    virtual bool CanBeInteractedWith_Implementation(AController* InteractingController) const override;
    virtual float GetInteractionDistance_Implementation() const override;
    virtual void Interact_Implementation(AController* InteractingController) override;

    UFUNCTION(BlueprintCallable, Category = "RIDGE|Interaction")
    void SetInteractionAvailable(bool bNewAvailable);

    UFUNCTION(BlueprintImplementableEvent, Category = "RIDGE|Interaction")
    void ReceiveInteraction(AController* InteractingController);

    UFUNCTION(BlueprintImplementableEvent, Category = "RIDGE|Interaction")
    void ReceiveAvailabilityChanged(bool bIsAvailable);

    virtual void GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const override;

private:
    UFUNCTION()
    void OnRep_InteractionAvailable();
};
